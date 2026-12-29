#!/usr/bin/env bash
set -e

# Load env vars (e.g. NPM_REMOTE_TOKEN)
if [ -f .env ]; then
  source .env
fi

trap 'kill 0' EXIT

# One backend serves every game's API (e.g. /api/mm/games, /api/fq/games)
(cd backend && uv run uvicorn app.main:app --reload --port 8000) &

# One Vite dev server serves every game's SPA at http://localhost:5173/<slug>/
(cd frontend && npm run dev) &

wait
