import asyncio
import json
import os
import subprocess
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any, Optional

import httpx
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

CONFIG_PATH = os.getenv("ENGINES_CONFIG_PATH", "/app/config/engines.json")

FORMAT_SPECS: dict[str, tuple[str, list[str]]] = {
    "wav": ("audio/wav", []),
    "mp3": ("audio/mpeg", ["-f", "mp3", "-b:a", "192k"]),
    "opus": ("audio/ogg", ["-c:a", "libopus", "-b:a", "128k", "-f", "ogg"]),
    "aac": ("audio/aac", ["-c:a", "aac", "-b:a", "192k", "-f", "adts"]),
    "flac": ("audio/flac", ["-c:a", "flac", "-f", "flac"]),
    "pcm": ("audio/pcm", ["-f", "s16le", "-ar", "24000", "-ac", "1"]),
}

VOICES_HTML = r"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>TTS 話者一覧 - voice-engine-openai-tts-proxy</title>
  <style>
    :root {
      color-scheme: light dark;
      --bg: #f5f6f8;
      --card: #ffffff;
      --text: #1c2026;
      --muted: #5c6672;
      --border: #d9dfe6;
      --accent: #2563eb;
      --accent-hover: #1d4ed8;
      --accent-soft: #e0ecff;
      --accent-text: #1e40af;
      --chip-bg: #eef1f5;
      --warn-bg: #fff4e5;
      --warn-border: #f5c27c;
      --warn-text: #7a4600;
      --err-bg: #fdecec;
      --err-border: #f2a9a9;
      --err-text: #8b1d1d;
      --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #111317;
        --card: #1a1e25;
        --text: #e6ebf1;
        --muted: #9aa5b4;
        --border: #2f3642;
        --accent: #4f8cff;
        --accent-hover: #6aa0ff;
        --accent-soft: #1f3354;
        --accent-text: #b7d2ff;
        --chip-bg: #252b35;
        --warn-bg: #362814;
        --warn-border: #78531b;
        --warn-text: #ffd28e;
        --err-bg: #3a1d1f;
        --err-border: #7a3036;
        --err-text: #ffb4b8;
      }
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, "Segoe UI", "Hiragino Kaku Gothic ProN", "Yu Gothic UI", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .wrap {
      max-width: 1180px;
      margin: 0 auto;
      padding: 20px 16px 40px;
    }
    header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 16px;
    }
    h1 {
      margin: 0;
      font-size: 1.35rem;
    }
    h2 {
      margin: 0 0 10px;
      font-size: 1.05rem;
    }
    .links {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
      font-size: 0.9rem;
    }
    .links a {
      color: var(--accent);
      text-decoration: none;
    }
    .links a:hover { text-decoration: underline; }
    .meta {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 14px;
      font-size: 0.85rem;
      color: var(--muted);
    }
    .badge {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      background: var(--chip-bg);
      color: var(--text);
      font-size: 0.8rem;
      white-space: nowrap;
    }
    .badge-accent {
      background: var(--accent-soft);
      color: var(--accent-text);
      font-family: var(--mono);
    }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
      margin-bottom: 16px;
    }
    .sticky-player {
      position: sticky;
      top: 0;
      z-index: 10;
      box-shadow: 0 2px 10px rgba(0, 0, 0, 0.08);
    }
    .banner {
      padding: 10px 12px;
      border-radius: 8px;
      margin-bottom: 12px;
      font-size: 0.88rem;
      border: 1px solid transparent;
      display: none;
    }
    .banner.warn {
      display: block;
      background: var(--warn-bg);
      border-color: var(--warn-border);
      color: var(--warn-text);
    }
    .banner.err {
      display: block;
      background: var(--err-bg);
      border-color: var(--err-border);
      color: var(--err-text);
    }
    .row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
    }
    .field {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 0.88rem;
    }
    .field-grow {
      flex: 1 1 280px;
    }
    input[type="text"], input[type="number"], select {
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 6px 10px;
      font-size: 0.9rem;
    }
    input[type="text"] {
      width: 100%;
    }
    input[type="number"] {
      width: 72px;
    }
    button {
      background: var(--chip-bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 5px 10px;
      font-size: 0.84rem;
      cursor: pointer;
      white-space: nowrap;
    }
    button:hover:not(:disabled) {
      border-color: var(--accent);
    }
    button:disabled {
      opacity: 0.6;
      cursor: wait;
    }
    button.primary {
      background: var(--accent);
      color: #fff;
      border-color: var(--accent);
    }
    button.primary:hover:not(:disabled) {
      background: var(--accent-hover);
    }
    button.active {
      background: var(--accent-soft);
      color: var(--accent-text);
      border-color: var(--accent);
      font-weight: 600;
    }
    .player-row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;
      margin-top: 10px;
    }
    audio {
      height: 36px;
      flex: 1 1 260px;
      min-width: 220px;
    }
    .status {
      font-size: 0.84rem;
      color: var(--muted);
      word-break: break-all;
    }
    .status.error {
      color: var(--err-text);
    }
    .table-wrap {
      overflow-x: auto;
      margin-top: 10px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.88rem;
    }
    th, td {
      text-align: left;
      padding: 8px 10px;
      border-bottom: 1px solid var(--border);
      vertical-align: middle;
    }
    th {
      font-size: 0.8rem;
      color: var(--muted);
      white-space: nowrap;
    }
    tr:hover td {
      background: rgba(127, 127, 127, 0.06);
    }
    code.mono {
      font-family: var(--mono);
      font-size: 0.84rem;
      word-break: break-all;
    }
    .actions {
      display: flex;
      gap: 6px;
      flex-wrap: nowrap;
    }
    .count {
      margin-left: auto;
      font-size: 0.84rem;
      color: var(--muted);
      white-space: nowrap;
    }
    .empty {
      color: var(--muted);
      text-align: center;
      padding: 18px 8px;
    }
    .alias-chips {
      display: inline-flex;
      flex-wrap: wrap;
      gap: 4px;
      margin-left: 6px;
    }
    .toolbar-top {
      justify-content: space-between;
      margin-bottom: 8px;
    }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>TTS 話者一覧</h1>
      <div class="links">
        <a href="/docs">API Docs (/docs)</a>
        <a href="/v1/voices">JSON (/v1/voices)</a>
        <a href="/health">Health (/health)</a>
        <button type="button" id="refresh-btn">キャッシュ再読込</button>
      </div>
    </header>

    <div class="meta" id="meta-info">読込中...</div>
    <div class="banner" id="health-banner"></div>
    <div class="banner" id="error-banner"></div>

    <section class="card sticky-player">
      <div class="row">
        <label class="field field-grow" for="preview-text">
          <span style="white-space:nowrap;">試聴テキスト</span>
          <input type="text" id="preview-text" value="こんにちは。音声合成のテストです。">
        </label>
        <label class="field" for="preview-speed">
          <span>速度</span>
          <input type="number" id="preview-speed" min="0.5" max="2.0" step="0.1" value="1.0">
        </label>
        <label class="field" for="preview-format">
          <span>形式</span>
          <select id="preview-format">
            <option value="mp3" selected>mp3</option>
            <option value="wav">wav</option>
            <option value="opus">opus</option>
          </select>
        </label>
      </div>
      <div class="player-row">
        <audio id="audio-player" controls></audio>
        <div class="status" id="player-status">各行の「試聴」ボタンで再生できます。</div>
      </div>
    </section>

    <section class="card">
      <div class="row toolbar-top">
        <h2 style="margin:0;">エイリアス一覧</h2>
        <span class="count" id="alias-count"></span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>エイリアス</th>
              <th>指定先</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody id="alias-tbody"></tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="row toolbar-top">
        <h2 style="margin:0;">話者一覧</h2>
        <span class="count" id="voice-count"></span>
      </div>
      <div class="row" style="margin-bottom:10px;">
        <div class="row" id="engine-filters"></div>
      </div>
      <div class="row">
        <label class="field field-grow" for="search-input">
          <input type="text" id="search-input" placeholder="話者名・スタイル・ID・エンジン・エイリアスで検索（エイリアス一覧も絞り込み）">
        </label>
        <button type="button" id="clear-btn">クリア</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>エンジン</th>
              <th>話者</th>
              <th>スタイル</th>
              <th>ID</th>
              <th>voice_string</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody id="voice-tbody"></tbody>
        </table>
      </div>
    </section>
  </div>

  <script>
    const state = {
      data: null,
      health: null,
      engine: "all",
      query: "",
    };

    let currentAudioUrl = null;
    let currentAbort = null;
    let activePlayBtn = null;

    const metaInfo = document.getElementById("meta-info");
    const healthBanner = document.getElementById("health-banner");
    const errorBanner = document.getElementById("error-banner");
    const refreshBtn = document.getElementById("refresh-btn");
    const previewText = document.getElementById("preview-text");
    const previewSpeed = document.getElementById("preview-speed");
    const previewFormat = document.getElementById("preview-format");
    const audioPlayer = document.getElementById("audio-player");
    const playerStatus = document.getElementById("player-status");
    const aliasCount = document.getElementById("alias-count");
    const aliasTbody = document.getElementById("alias-tbody");
    const voiceCount = document.getElementById("voice-count");
    const engineFilters = document.getElementById("engine-filters");
    const searchInput = document.getElementById("search-input");
    const clearBtn = document.getElementById("clear-btn");
    const voiceTbody = document.getElementById("voice-tbody");

    function norm(s) {
      return String(s ?? "").trim().toLowerCase().replace(/：/g, ":");
    }

    function el(tag, props, children) {
      const node = document.createElement(tag);
      if (props) {
        for (const [k, v] of Object.entries(props)) {
          if (k === "className") node.className = v;
          else if (k === "text") node.textContent = v;
          else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
          else node.setAttribute(k, v);
        }
      }
      if (children) {
        for (const c of children) {
          if (c !== null && c !== undefined) {
            node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
          }
        }
      }
      return node;
    }

    function setBanner(node, cls, msg) {
      if (!msg) {
        node.className = "banner";
        node.textContent = "";
        return;
      }
      node.className = "banner " + cls;
      node.textContent = msg;
    }

    function fallbackCopy(text) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.top = "-9999px";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      try {
        ta.select();
        return document.execCommand("copy");
      } finally {
        document.body.removeChild(ta);
      }
    }

    async function copyText(text, btn) {
      let ok = false;
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
          ok = true;
        } else {
          ok = fallbackCopy(text);
        }
      } catch (_) {
        ok = fallbackCopy(text);
      }
      if (!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent;
      if (btn._copyTimer) clearTimeout(btn._copyTimer);
      btn.textContent = ok ? "コピー済み" : "失敗";
      btn._copyTimer = setTimeout(() => {
        btn.textContent = btn.dataset.origLabel;
      }, 1200);
      if (!ok) {
        playerStatus.className = "status error";
        playerStatus.textContent = "コピーに失敗しました: " + text;
      }
    }

    function resetPlayButton() {
      if (activePlayBtn) {
        activePlayBtn.disabled = false;
        activePlayBtn.textContent = "試聴";
        activePlayBtn = null;
      }
    }

    async function playVoice(voice, btn) {
      const text = previewText.value.trim();
      if (!text) {
        playerStatus.className = "status error";
        playerStatus.textContent = "試聴テキストを入力してください。";
        previewText.focus();
        return;
      }
      const speedVal = parseFloat(previewSpeed.value);
      const speed = Number.isFinite(speedVal) ? Math.min(2.0, Math.max(0.5, speedVal)) : 1.0;
      const fmt = previewFormat.value || "mp3";

      if (currentAbort) currentAbort.abort();
      resetPlayButton();

      const ctrl = new AbortController();
      currentAbort = ctrl;
      activePlayBtn = btn;
      btn.disabled = true;
      btn.textContent = "合成中";

      playerStatus.className = "status";
      playerStatus.textContent = "合成中: " + voice;

      try {
        const resp = await fetch("/v1/audio/speech", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            model: "tts-1",
            input: text,
            voice: voice,
            response_format: fmt,
            speed: speed,
          }),
          signal: ctrl.signal,
        });

        if (!resp.ok) {
          let detail = "HTTP " + resp.status;
          try {
            const errJson = await resp.json();
            if (errJson && errJson.detail) detail += ": " + errJson.detail;
          } catch (_) {}
          throw new Error(detail);
        }

        const blob = await resp.blob();
        if (ctrl.signal.aborted) return;

        if (currentAudioUrl) URL.revokeObjectURL(currentAudioUrl);
        currentAudioUrl = URL.createObjectURL(blob);
        audioPlayer.src = currentAudioUrl;

        const eng = resp.headers.get("X-TTS-Engine") || "";
        const rawSp = resp.headers.get("X-TTS-Speaker") || "";
        const sid = resp.headers.get("X-TTS-Style-Id") || "";
        let sp = rawSp;
        try { sp = decodeURIComponent(rawSp); } catch (_) {}

        playerStatus.className = "status";
        playerStatus.textContent = "再生中: " + eng + " / " + sp + " (ID: " + sid + ")";
        try {
          await audioPlayer.play();
        } catch (_) {
          playerStatus.textContent += "（自動再生がブロックされたため再生ボタンを押してください）";
        }
      } catch (err) {
        if (err && err.name === "AbortError") return;
        playerStatus.className = "status error";
        playerStatus.textContent = "試聴エラー: " + (err ? err.message : String(err));
      } finally {
        if (currentAbort === ctrl) {
          currentAbort = null;
          resetPlayButton();
        }
      }
    }

    function buildAliasLookup(aliases) {
      const map = new Map();
      for (const [k, v] of Object.entries(aliases || {})) {
        const nk = norm(v);
        if (!map.has(nk)) map.set(nk, []);
        map.get(nk).push(k);
      }
      return map;
    }

    function getAliasesForVoice(v, aliasMap) {
      const hits = new Set();
      for (const a of (aliasMap.get(norm(v.voice_string)) || [])) hits.add(a);
      if (v.style === "ノーマル") {
        for (const a of (aliasMap.get(norm(v.engine + ":" + v.speaker)) || [])) hits.add(a);
      }
      return Array.from(hits);
    }

    function renderMeta() {
      metaInfo.textContent = "";
      if (!state.data) return;
      const voices = state.data.voices || [];
      const aliases = state.data.aliases || {};
      const order = (state.data.search_order || []).join(" → ") || "(未設定)";
      metaInfo.appendChild(el("span", { className: "badge", text: "デフォルト: " + (state.data.default_voice || "-") }));
      metaInfo.appendChild(el("span", { className: "badge", text: "検索順: " + order }));
      metaInfo.appendChild(el("span", { className: "badge", text: "話者スタイル数: " + voices.length }));
      metaInfo.appendChild(el("span", { className: "badge", text: "エイリアス数: " + Object.keys(aliases).length }));
    }

    function renderHealth() {
      if (!state.health || !state.health.engines) {
        setBanner(healthBanner, "", "");
        return;
      }
      const issues = [];
      for (const [name, info] of Object.entries(state.health.engines)) {
        if (info.enabled === false) {
          issues.push(name + " (無効)");
        } else if (!info.ok) {
          issues.push(name + " (" + (info.last_error || "接続不可") + ")");
        }
      }
      if (issues.length > 0) {
        setBanner(healthBanner, "warn", "一部エンジンが利用不可またはキャッシュ保持中です: " + issues.join(" / "));
      } else {
        setBanner(healthBanner, "", "");
      }
    }

    function renderEngineFilters() {
      engineFilters.textContent = "";
      if (!state.data) return;
      const voices = state.data.voices || [];
      const counts = new Map();
      for (const v of voices) {
        counts.set(v.engine, (counts.get(v.engine) || 0) + 1);
      }
      const engines = [];
      const seen = new Set();
      for (const e of (state.data.search_order || [])) {
        if (!seen.has(e)) { seen.add(e); engines.push(e); }
      }
      for (const e of counts.keys()) {
        if (!seen.has(e)) { seen.add(e); engines.push(e); }
      }
      if (state.health && state.health.engines) {
        for (const e of Object.keys(state.health.engines)) {
          if (!seen.has(e)) { seen.add(e); engines.push(e); }
        }
      }

      if (state.engine !== "all" && !seen.has(state.engine)) state.engine = "all";

      const makeBtn = (key, label) => {
        const isActive = state.engine === key;
        return el("button", {
          type: "button",
          className: isActive ? "active" : "",
          "aria-pressed": isActive ? "true" : "false",
          text: label,
          onclick: () => {
            state.engine = key;
            renderEngineFilters();
            renderVoices();
          },
        });
      };

      engineFilters.appendChild(makeBtn("all", "すべて (" + voices.length + ")"));
      for (const e of engines) {
        engineFilters.appendChild(makeBtn(e, e + " (" + (counts.get(e) || 0) + ")"));
      }
    }

    function renderAliases() {
      aliasTbody.textContent = "";
      if (!state.data) return;
      const entries = Object.entries(state.data.aliases || {});
      const q = norm(state.query);
      const filtered = q
        ? entries.filter(([k, v]) => norm(k).includes(q) || norm(v).includes(q))
        : entries;

      aliasCount.textContent = "表示: " + filtered.length + " / " + entries.length + " 件";

      if (filtered.length === 0) {
        aliasTbody.appendChild(
          el("tr", null, [el("td", { colspan: "3", className: "empty", text: "該当するエイリアスはありません。" })])
        );
        return;
      }

      const frag = document.createDocumentFragment();
      for (const [k, v] of filtered) {
        const copyBtn = el("button", { type: "button", text: "コピー" });
        copyBtn.addEventListener("click", () => copyText(k, copyBtn));
        const playBtn = el("button", { type: "button", className: "primary", text: "試聴" });
        playBtn.addEventListener("click", () => playVoice(k, playBtn));

        frag.appendChild(el("tr", null, [
          el("td", null, [el("code", { className: "mono", text: k })]),
          el("td", null, [el("code", { className: "mono", text: v })]),
          el("td", null, [el("div", { className: "actions" }, [copyBtn, playBtn])]),
        ]));
      }
      aliasTbody.appendChild(frag);
    }

    function renderVoices() {
      voiceTbody.textContent = "";
      if (!state.data) return;
      const voices = state.data.voices || [];
      const aliasMap = buildAliasLookup(state.data.aliases);
      const q = norm(state.query);

      const filtered = voices.filter((v) => {
        if (state.engine !== "all" && v.engine !== state.engine) return false;
        if (!q) return true;
        const matchedAliases = getAliasesForVoice(v, aliasMap);
        const hay = norm(
          [v.engine, v.speaker, v.style, v.id, v.voice_string, ...matchedAliases].join(" ")
        );
        return hay.includes(q);
      });

      voiceCount.textContent = "表示: " + filtered.length + " / " + voices.length + " 件";

      if (filtered.length === 0) {
        voiceTbody.appendChild(
          el("tr", null, [el("td", { colspan: "6", className: "empty", text: "該当する話者はありません。" })])
        );
        return;
      }

      const frag = document.createDocumentFragment();
      for (const v of filtered) {
        const matchedAliases = getAliasesForVoice(v, aliasMap);
        const speakerCell = el("td", null, [v.speaker]);
        if (matchedAliases.length > 0) {
          const chips = el("span", { className: "alias-chips" });
          for (const a of matchedAliases) {
            chips.appendChild(el("span", { className: "badge badge-accent", text: a }));
          }
          speakerCell.appendChild(chips);
        }

        const copyBtn = el("button", { type: "button", text: "コピー" });
        copyBtn.addEventListener("click", () => copyText(v.voice_string, copyBtn));
        const playBtn = el("button", { type: "button", className: "primary", text: "試聴" });
        playBtn.addEventListener("click", () => playVoice(v.voice_string, playBtn));

        frag.appendChild(el("tr", null, [
          el("td", null, [el("span", { className: "badge", text: v.engine })]),
          speakerCell,
          el("td", { text: v.style }),
          el("td", null, [el("code", { className: "mono", text: String(v.id) })]),
          el("td", null, [el("code", { className: "mono", text: v.voice_string })]),
          el("td", null, [el("div", { className: "actions" }, [copyBtn, playBtn])]),
        ]));
      }
      voiceTbody.appendChild(frag);
    }

    async function loadData() {
      setBanner(errorBanner, "", "");
      const [vRes, hRes] = await Promise.allSettled([
        fetch("/v1/voices", { cache: "no-store" }),
        fetch("/health", { cache: "no-store" }),
      ]);

      if (vRes.status === "fulfilled" && vRes.value.ok) {
        state.data = await vRes.value.json();
      } else {
        const reason = vRes.status === "fulfilled" ? ("HTTP " + vRes.value.status) : String(vRes.reason);
        setBanner(errorBanner, "err", "話者一覧の取得に失敗しました: " + reason);
      }

      if (hRes.status === "fulfilled" && hRes.value.ok) {
        state.health = await hRes.value.json();
      } else {
        state.health = null;
      }

      renderMeta();
      renderHealth();
      renderEngineFilters();
      renderAliases();
      renderVoices();
    }

    refreshBtn.addEventListener("click", async () => {
      refreshBtn.disabled = true;
      refreshBtn.textContent = "更新中...";
      try {
        const resp = await fetch("/api/refresh", { method: "POST" });
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        await loadData();
      } catch (err) {
        setBanner(errorBanner, "err", "キャッシュ再読込に失敗しました: " + (err ? err.message : String(err)));
      } finally {
        refreshBtn.disabled = false;
        refreshBtn.textContent = "キャッシュ再読込";
      }
    });

    searchInput.addEventListener("input", () => {
      state.query = searchInput.value;
      renderAliases();
      renderVoices();
    });

    clearBtn.addEventListener("click", () => {
      searchInput.value = "";
      state.query = "";
      state.engine = "all";
      renderEngineFilters();
      renderAliases();
      renderVoices();
    });

    loadData();
  </script>
</body>
</html>
"""


@dataclass
class EngineState:
    speakers: list[dict[str, Any]]
    fetched_at: float = 0.0
    last_error: Optional[str] = None
    ok: bool = False


class ConfigStore:
    def __init__(self, config_path: str) -> None:
        self.config_path = config_path
        self._cfg: dict[str, Any] = {}
        self._cfg_mtime: float = -1.0
        self._aliases: dict[str, str] = {}
        self._alias_mtime: float = -1.0
        self._alias_path: str = ""
        self.reload_if_needed(force=True)

    def reload_if_needed(self, force: bool = False) -> None:
        try:
            mtime = os.path.getmtime(self.config_path)
            if force or mtime != self._cfg_mtime:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    self._cfg = json.load(f)
                self._cfg_mtime = mtime
        except Exception as e:
            if not self._cfg:
                raise RuntimeError(f"Failed to load config {self.config_path}: {e}") from e

        alias_path = self._cfg.get("alias_file") or ""
        if alias_path != self._alias_path:
            self._alias_path = alias_path
            self._alias_mtime = -1.0

        if alias_path and os.path.exists(alias_path):
            try:
                amtime = os.path.getmtime(alias_path)
                if force or amtime != self._alias_mtime:
                    with open(alias_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        self._aliases = {str(k): str(v) for k, v in data.items()}
                    self._alias_mtime = amtime
            except Exception:
                pass
        elif not alias_path or not os.path.exists(alias_path):
            self._aliases = {}

    @property
    def cfg(self) -> dict[str, Any]:
        return self._cfg

    @property
    def aliases(self) -> dict[str, str]:
        return self._aliases


store = ConfigStore(CONFIG_PATH)
engine_states: dict[str, EngineState] = {}
cache_lock = asyncio.Lock()

app = FastAPI(title="voice-engine-openai-tts-proxy", version="1.1.0")


class SpeechRequest(BaseModel):
    model: Optional[str] = None
    input: str = Field(..., min_length=1)
    voice: Optional[str] = "auto"
    response_format: Optional[str] = None
    speed: float = 1.0


def _get_engine_cfg(engine_key: str) -> dict[str, Any]:
    return store.cfg.get("engines", {}).get(engine_key, {})


def _normalize_text(s: str) -> str:
    return (s or "").strip().replace("：", ":")


async def refresh_engine_speakers(engine_key: str, force: bool = False) -> EngineState:
    eng = _get_engine_cfg(engine_key)
    ttl = float(store.cfg.get("cache_ttl_seconds", 300))
    now = time.time()
    state = engine_states.setdefault(engine_key, EngineState(speakers=[]))

    if not eng.get("enabled", True):
        state.ok = False
        state.last_error = "Engine disabled"
        return state

    if not force and state.fetched_at > 0 and (now - state.fetched_at) < ttl:
        return state

    url = eng["url"].rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{url}/speakers")
            resp.raise_for_status()
            data = resp.json()
        state.speakers = data if isinstance(data, list) else []
        state.fetched_at = now
        state.last_error = None
        state.ok = True
    except Exception as e:
        state.last_error = str(e)
        state.ok = False
    return state


async def refresh_all_speakers(force: bool = False) -> None:
    async with cache_lock:
        engines = store.cfg.get("engines", {})
        await asyncio.gather(
            *(refresh_engine_speakers(k, force=force) for k in engines.keys())
        )


def _match_style_in_speakers(
    speakers: list[dict[str, Any]], query: str
) -> tuple[Optional[tuple[str, str, int]], Optional[tuple[str, list[str]]]]:
    q_cf = query.casefold()

    for sp in speakers:
        sp_name = sp.get("name", "")
        styles = sp.get("styles") or []
        if not styles:
            continue
        if sp_name == query or sp_name.casefold() == q_cf:
            chosen = next((st for st in styles if st.get("name") == "ノーマル"), styles[0])
            return (sp_name, chosen["name"], int(chosen["id"])), None

    if ":" in query:
        sp_q, st_q = [part.strip() for part in query.split(":", 1)]
        sp_q_cf = sp_q.casefold()
        st_q_cf = st_q.casefold()
        partial_hit: Optional[tuple[str, list[str]]] = None

        for sp in speakers:
            sp_name = sp.get("name", "")
            if sp_name == sp_q or sp_name.casefold() == sp_q_cf:
                styles = sp.get("styles") or []
                for st in styles:
                    if st.get("name") == st_q:
                        return (sp_name, st["name"], int(st["id"])), None
                for st in styles:
                    if st.get("name", "").casefold() == st_q_cf:
                        return (sp_name, st["name"], int(st["id"])), None
                partial_hit = (sp_name, [st.get("name", "") for st in styles])
        return None, partial_hit

    return None, None


async def resolve_voice(
    raw_model: Optional[str], raw_voice: Optional[str]
) -> tuple[str, str, str, int]:
    store.reload_if_needed()
    cfg = store.cfg
    engines: dict[str, Any] = cfg.get("engines", {})
    aliases = store.aliases

    model_norm = _normalize_text(raw_model or cfg.get("default_model", "tts-1")).lower()
    voice_norm = _normalize_text(raw_voice or "")

    scope_engine: Optional[str] = model_norm if model_norm in engines else None

    expr = voice_norm
    if voice_norm in aliases:
        expr = _normalize_text(aliases[voice_norm])
    elif voice_norm.lower() in {k.lower(): k for k in aliases}:
        matched_key = {k.lower(): k for k in aliases}[voice_norm.lower()]
        expr = _normalize_text(aliases[matched_key])

    if expr == "" or expr.lower() == "auto":
        if scope_engine:
            expr = _normalize_text(engines[scope_engine].get("default_speaker", ""))
        else:
            expr = _normalize_text(cfg.get("default_voice", ""))

    search_engines: list[str]
    query = expr
    if ":" in expr:
        prefix, rest = expr.split(":", 1)
        prefix_l = prefix.strip().lower()
        if prefix_l in engines:
            if not rest.strip():
                raise HTTPException(
                    status_code=400,
                    detail=f"Empty speaker query after engine prefix '{prefix_l}:'.",
                )
            if not engines[prefix_l].get("enabled", True):
                raise HTTPException(
                    status_code=503,
                    detail=f"Engine '{prefix_l}' is disabled.",
                )
            search_engines = [prefix_l]
            query = rest.strip()
        else:
            search_engines = (
                [scope_engine]
                if scope_engine
                else [e for e in cfg.get("search_order", list(engines.keys())) if engines.get(e, {}).get("enabled", True)]
            )
    else:
        search_engines = (
            [scope_engine]
            if scope_engine
            else [e for e in cfg.get("search_order", list(engines.keys())) if engines.get(e, {}).get("enabled", True)]
        )

    if not search_engines:
        raise HTTPException(status_code=503, detail="No enabled TTS engines configured.")

    await refresh_all_speakers(force=False)

    if len(search_engines) == 1:
        ek = search_engines[0]
        st = engine_states.get(ek)
        if not engines.get(ek, {}).get("enabled", True):
            raise HTTPException(status_code=503, detail=f"Engine '{ek}' is disabled.")
        if st and not st.speakers and not st.ok:
            raise HTTPException(
                status_code=503,
                detail=f"Engine '{ek}' is unavailable: {st.last_error}",
            )

    if query.isascii() and query.isdigit():
        target_id = int(query)
        for ek in search_engines:
            st = engine_states.get(ek)
            if not st:
                continue
            for sp in st.speakers:
                for style in sp.get("styles") or []:
                    if int(style.get("id", -1)) == target_id:
                        return ek, sp.get("name", ""), style.get("name", ""), target_id

    style_hints: list[str] = []
    for ek in search_engines:
        st = engine_states.get(ek)
        if not st:
            continue
        hit, partial = _match_style_in_speakers(st.speakers, query)
        if hit:
            sp_name, st_name, st_id = hit
            return ek, sp_name, st_name, st_id
        if partial:
            sp_name, avail = partial
            style_hints.append(f"{ek}:{sp_name} -> {avail}")

    msg = (
        f"Voice '{raw_voice}' could not be resolved (normalized query='{query}', "
        f"searched engines={search_engines}). Check GET /v1/voices."
    )
    if style_hints:
        msg += f" Available styles: {'; '.join(style_hints)}"
    raise HTTPException(status_code=400, detail=msg)


def _convert_audio_ffmpeg(wav_bytes: bytes, fmt: str) -> tuple[bytes, str]:
    media_type, ff_args = FORMAT_SPECS[fmt]
    if fmt == "wav":
        return wav_bytes, media_type

    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", *ff_args, "pipe:1"]
    proc = subprocess.run(cmd, input=wav_bytes, capture_output=True)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise HTTPException(status_code=500, detail=f"ffmpeg conversion failed: {err}")
    return proc.stdout, media_type


@app.on_event("startup")
async def on_startup() -> None:
    await refresh_all_speakers(force=True)


@app.get("/health")
async def health() -> dict[str, Any]:
    store.reload_if_needed()
    return {
        "status": "ok",
        "engines": {
            k: {
                "enabled": v.get("enabled", True),
                "ok": engine_states.get(k, EngineState([])).ok,
                "speaker_count": len(engine_states.get(k, EngineState([])).speakers),
                "last_error": engine_states.get(k, EngineState([])).last_error,
            }
            for k, v in store.cfg.get("engines", {}).items()
        },
    }


@app.get("/voices", response_class=HTMLResponse)
async def voices_page() -> HTMLResponse:
    return HTMLResponse(content=VOICES_HTML)


@app.get("/v1/models")
async def list_models() -> dict[str, Any]:
    store.reload_if_needed()
    model_ids: list[str] = list(store.cfg.get("generic_models", ["tts-1", "tts-1-hd", "voicevox-v1"]))
    for ek, ev in store.cfg.get("engines", {}).items():
        if ev.get("enabled", True) and ek not in model_ids:
            model_ids.append(ek)
    return {
        "object": "list",
        "data": [
            {"id": m, "object": "model", "created": 0, "owned_by": "voice-engine-openai-tts-proxy"}
            for m in model_ids
        ],
    }


@app.get("/v1/audio/voices")
@app.get("/v1/voices")
async def list_voices() -> dict[str, Any]:
    store.reload_if_needed()
    await refresh_all_speakers(force=False)
    voices: list[dict[str, Any]] = []
    for ek in store.cfg.get("engines", {}).keys():
        st = engine_states.get(ek, EngineState([]))
        for sp in st.speakers:
            sp_name = sp.get("name", "")
            for style in sp.get("styles") or []:
                st_name = style.get("name", "")
                voices.append(
                    {
                        "engine": ek,
                        "speaker": sp_name,
                        "style": st_name,
                        "id": style.get("id"),
                        "voice_string": f"{ek}:{sp_name}:{st_name}",
                    }
                )
    return {
        "default_voice": store.cfg.get("default_voice"),
        "search_order": store.cfg.get("search_order", []),
        "aliases": store.aliases,
        "voices": voices,
    }


@app.post("/api/refresh")
async def api_refresh() -> dict[str, Any]:
    store.reload_if_needed(force=True)
    await refresh_all_speakers(force=True)
    return await health()


@app.post("/v1/audio/speech")
@app.post("/audio/speech")
async def create_speech(req: SpeechRequest) -> Response:
    store.reload_if_needed()
    text = req.input.strip()
    if not text:
        raise HTTPException(status_code=400, detail="'input' must not be empty.")

    fmt = (req.response_format or store.cfg.get("default_response_format", "mp3")).strip().lower()
    if fmt not in FORMAT_SPECS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported response_format '{fmt}'. Supported: {sorted(FORMAT_SPECS.keys())}",
        )

    speed = max(0.5, min(2.0, float(req.speed)))
    engine_key, sp_name, st_name, style_id = await resolve_voice(req.model, req.voice)
    eng = _get_engine_cfg(engine_key)
    base_url = eng["url"].rstrip("/")
    timeout = float(eng.get("timeout_seconds", 60))

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            q_resp = await client.post(
                f"{base_url}/audio_query",
                params={"text": text, "speaker": style_id},
            )
            q_resp.raise_for_status()
            audio_query = q_resp.json()
            audio_query["speedScale"] = speed

            s_resp = await client.post(
                f"{base_url}/synthesis",
                params={"speaker": style_id},
                json=audio_query,
            )
            s_resp.raise_for_status()
            wav_bytes = s_resp.content
    except httpx.RequestError as e:
        raise HTTPException(
            status_code=503,
            detail=f"Failed to communicate with engine '{engine_key}': {e}",
        ) from e
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=502,
            detail=f"Engine '{engine_key}' returned HTTP {e.response.status_code}: {e.response.text[:300]}",
        ) from e

    audio_bytes, media_type = _convert_audio_ffmpeg(wav_bytes, fmt)
    headers = {
        "X-TTS-Engine": engine_key,
        "X-TTS-Speaker": urllib.parse.quote(f"{sp_name}:{st_name}", safe=":"),
        "X-TTS-Style-Id": str(style_id),
    }
    return Response(content=audio_bytes, media_type=media_type, headers=headers)
