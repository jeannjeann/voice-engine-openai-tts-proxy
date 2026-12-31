
# voice-engine-openai-tts-proxy

VOICEVOX・VOICEVOX Nemo・AivisSpeech を束ね、エイリアスやエンジン接頭辞による話者解決に対応した OpenAI 互換 TTS プロキシです。

## 特徴

- `config/engines.json` による 3 エンジン（`voicevox` / `nemo` / `aivis`）のルーティング
- `mtime` 監視による `config/voice_aliases.json` のホットリロード
- サイレントフォールバックなしの 6 段階話者解決
- エンジンごとの `/speakers` キャッシュ（障害時は stale-while-error で切り離し）
- `ffmpeg` による音声フォーマット変換（`wav` / `mp3` / `opus` / `aac` / `flac` / `pcm`）
- 解決結果を確認するためのレスポンスヘッダ（`X-TTS-Engine`、`X-TTS-Speaker`、`X-TTS-Style-Id`）

## セットアップ

```bash
cp config/engines.example.json config/engines.json
cp config/voice_aliases.example.json config/voice_aliases.json
docker compose -f docker-compose.example.yml up -d --build

```

## エンドポイント

- `POST /v1/audio/speech`（互換エイリアス: `POST /audio/speech`）: OpenAI 互換の音声合成
- `GET /v1/models`: 利用可能なモデル一覧と有効なエンジン ID
- `GET /v1/voices`: エイリアス辞書とキャッシュ済み話者一覧
- `POST /api/refresh`: 設定・エイリアス・`/speakers` キャッシュの即時再読込
- `GET /health`: プロキシおよび各エンジンの稼働状態
- `GET /voices`: ブラウザ向け話者・エイリアス一覧ページ（検索・絞り込み・コピー・試聴対応）

## 話者解決の優先順位

1. エイリアス展開（1 ホップ・完全一致 → 大文字小文字無視）
2. 空文字または `auto`（`model` でエンジン指定があればその `default_speaker`、なければ `default_voice`）
3. エンジン接頭辞（`{engine}:{query}`）
4. スタイル ID 直接指定（数値）
5. `speaker` または `speaker:style`（スタイル省略時は `ノーマル` 優先）
6. 未解決時は `400 Bad Request`（対象エンジンが無効・不通の場合は `503`）

## リクエスト例

```bash
curl -i -s -X POST http://localhost:8000/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{"model":"tts-1","input":"こんにちは","voice":"aivis:まお:ノーマル","response_format":"mp3"}' \
  --output /tmp/out.mp3

```

## ライセンス

MIT
