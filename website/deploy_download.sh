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

# Optional: model-bundled installer, e.g.
#   OFFLINE_SETUP=../dist/vv2-Setup.exe ./deploy_download.sh user@server
if [[ -n "${OFFLINE_SETUP:-}" ]]; then
    [[ -f "$OFFLINE_SETUP" ]] || { echo "Offline installer not found: $OFFLINE_SETUP"; exit 1; }
    echo "Uploading offline installer (large) ..."
    ssh "$SERVER" "mkdir -p '$REMOTE_PATH/offline'"
    scp "$OFFLINE_SETUP" "$SERVER:$REMOTE_PATH/offline/vv2-Setup-offline.exe"
fi

echo "Done. Open: https://mingbai.vantlabltd.com/download/omnivoice/"
