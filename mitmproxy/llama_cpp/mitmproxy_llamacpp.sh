SCRIPT_DIR="${0:A:h}"

# Windows PC
# mitmproxy --mode reverse:http://192.168.68.150:8080 --listen-port 8080 -s "${SCRIPT_DIR}/save_json.py"

# Mac Mini M1
mitmproxy --mode reverse:http://0.0.0.0:9080 --listen-port 8080 -s "${SCRIPT_DIR}/save_json.py"
