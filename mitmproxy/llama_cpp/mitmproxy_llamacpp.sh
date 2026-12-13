#!/usr/bin/env zsh
#
# mitmproxy_llamacpp.sh
#
# Starts mitmproxy in reverse-proxy mode on port 8080, forwarding to either
# a Windows PC or a Mac Mini M1 upstream running llama.cpp, using
# save_json.py from this dir. Defaults to "pc".
#
# Usage:
#   ./mitmproxy_llamacpp.sh           # default: Windows PC
#   ./mitmproxy_llamacpp.sh -p pc     # Windows PC   (reverse -> http://192.168.68.150:8080)
#   ./mitmproxy_llamacpp.sh -p mac    # Mac Mini M1  (reverse -> http://0.0.0.0:9080)
#

SCRIPT_DIR="${0:A:h}"

usage() {
  echo "Usage: $0 [-p pc|mac]  (default: pc)"
  echo "  pc   Windows PC   (reverse -> http://192.168.68.150:8080)"
  echo "  mac  Mac Mini M1  (reverse -> http://0.0.0.0:9080)"
  exit 1
}

TARGET="pc"
while getopts "p:" opt; do
  case "$opt" in
    p) TARGET="$OPTARG" ;;
    *) usage ;;
  esac
done

case "$TARGET" in
  pc)  UPSTREAM="http://192.168.68.150:8080" ;;
  mac) UPSTREAM="http://0.0.0.0:9080" ;;
  *)   usage ;;
esac

mitmproxy --mode "reverse:${UPSTREAM}" --listen-port 8080 -s "${SCRIPT_DIR}/save_json.py"