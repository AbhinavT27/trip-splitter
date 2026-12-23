#!/usr/bin/env bash
# Build download/trip-splitter.zip for the Claude app upload.
# The folder inside must be named exactly "trip-splitter" (= the skill name).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist download/trip-splitter.zip && mkdir -p dist/stage/trip-splitter download
cp -r SKILL.md LICENSE README.md scripts samples references dist/stage/trip-splitter/
find dist/stage -name '__pycache__' -prune -exec rm -rf {} +
(cd dist/stage && zip -qr ../../download/trip-splitter.zip trip-splitter)
rm -rf dist
echo "built download/trip-splitter.zip"
