#!/usr/bin/env bash
# Runs once when the codespace is created. Safe to run again if it stopped partway.
set -e
python -m pip install uv
uv sync
docker compose up -d --wait
docker compose exec -T db createdb -U postgres notechat_test || echo "Test database already exists."
uv run python -m app.seed
