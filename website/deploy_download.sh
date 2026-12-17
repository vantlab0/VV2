#!/usr/bin/env bash
# Upload the vv2 download page to the web server.
# The installer itself is published on GitHub Releases by the build workflow.
# Usage: ./deploy_download.sh user@server [remote-path]
set -euo pipefail

SERVER="${1:?usage: deploy_download.sh user@server [remote-path]}"
REMOTE_PATH="${2:-/var/www/mingbai/download/omnivoice}"

ROOT="$(cd "$(dirname "$0")" && pwd)"
PAGE="$ROOT/download/omnivoice/index.html"

[[ -f "$PAGE" ]] || { echo "Download page not found: $PAGE"; exit 1; }

echo "Uploading to $SERVER:$REMOTE_PATH ..."
ssh "$SERVER" "mkdir -p '$REMOTE_PATH'"
scp "$PAGE" "$SERVER:$REMOTE_PATH/index.html"

echo "Done. Open: https://mingbai.vantlabltd.com/download/omnivoice/"
