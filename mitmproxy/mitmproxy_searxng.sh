#!/usr/bin/env zsh
#
# mitmproxy_searxng.sh
#
# Starts mitmdump in reverse-proxy mode on port 8089, forwarding to
# SearXNG running at localhost:8888. Uses save_searxng.py to log traffic.
#
# Usage:
#   ./mitmproxy_searxng.sh
#

SCRIPT_DIR="${0:A:h}"
SAVE_SCRIPT="${SCRIPT_DIR}/save_searxng.py"
UPSTREAM="http://localhost:8888"
LISTEN_PORT=8089

if [[ ! -f "$SAVE_SCRIPT" ]]; then
  echo "❌ Error: save_searxng.py not found at ${SAVE_SCRIPT}"
  exit 1
fi

echo "╔══════════════════════════════════════════════════╗"
echo "║          SearXNG Reverse Proxy Launcher          ║"
echo "╠══════════════════════════════════════════════════╣"
echo "║  Listening : ${LISTEN_PORT}"
echo "║  Upstream  : ${UPSTREAM}"
echo "║  Script    : ${SAVE_SCRIPT}"
echo "╚══════════════════════════════════════════════════╝"
echo ""

cleanup() {
  echo ""
  echo "🛑 Shutting down mitmproxy..."
  kill %1 2>/dev/null
  wait 2>/dev/null
  echo "✅ Proxy stopped."
  exit 0
}
trap cleanup SIGINT SIGTERM EXIT

echo "🚀 Starting SearXNG reverse proxy on port ${LISTEN_PORT}..."
mitmdump \
  --mode "reverse:${UPSTREAM}" \
  --listen-port "${LISTEN_PORT}" \
  -s "${SAVE_SCRIPT}" &

PROXY_PID=$!

echo ""
echo "✅ Proxy running in background (PID: ${PROXY_PID})."
echo "   Endpoint → http://localhost:${LISTEN_PORT}"
echo ""
echo "Press Ctrl+C to stop."
echo ""

wait