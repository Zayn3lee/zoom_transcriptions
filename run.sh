#!/bin/bash
set -e
cd "$(dirname "$0")"

if ! command -v uv >/dev/null 2>&1; then
    echo "uv is required to run zoom-transcriptions: https://docs.astral.sh/uv/"
    exit 1
fi

if [ ! -d .venv ]; then
    echo "First run: installing dependencies..."
    uv sync
    echo "Installing Chromium for Playwright..."
    uv run playwright install chromium
fi

exec uv run zoom-transcriptions --menu
