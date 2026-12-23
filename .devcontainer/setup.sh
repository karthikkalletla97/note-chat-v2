#!/usr/bin/env bash
# Runs once when the codespace is created.
set -e
pip install --quiet uv
uv sync
docker compose up -d --wait
docker compose exec -T db createdb -U postgres notechat_test
uv run python -m app.seed
