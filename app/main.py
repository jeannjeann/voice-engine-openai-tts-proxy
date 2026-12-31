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

app = FastAPI(title="voice-engine-openai-tts-proxy", version="1.0.0")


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