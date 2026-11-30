#!/bin/bash
cd "$(dirname "$0")"
exec uv run zoom-transcriptions --menu
