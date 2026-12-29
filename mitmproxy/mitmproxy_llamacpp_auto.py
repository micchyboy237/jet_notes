#!/usr/bin/env python3
"""
mitmproxy_llamacpp_auto.py

Automatically detects whether the PC or Mac llama.cpp server is available,
then starts mitmproxy in reverse-proxy mode pointing to the available host.

Usage:
    python mitmproxy_llamacpp_auto.py
"""

import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

# Configuration
PC_URL = "http://192.168.68.150:8080"
MAC_URL = "http://0.0.0.0:9080"
LISTEN_PORT = 8080
TIMEOUT = 2  # seconds to wait for connection check


def is_url_available(url, timeout=TIMEOUT):
    """Check if a URL is reachable by attempting a TCP connection."""
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        port = parsed.port

        if not host or not port:
            return False

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((host, port))
        sock.close()

        return result == 0
    except Exception:
        return False


def get_script_dir():
    """Get the directory where this script is located."""
    return Path(__file__).parent.resolve()


def start_mitmproxy(upstream_url):
    """Start mitmproxy with the specified upstream URL."""
    script_dir = get_script_dir()
    save_json_script = script_dir / "save_json.py"

    if not save_json_script.exists():
        print(f"Error: save_json.py not found at {save_json_script}")
        sys.exit(1)

    cmd = [
        "mitmproxy",
        "--mode",
        f"reverse:{upstream_url}",
        "--listen-port",
        str(LISTEN_PORT),
        "-s",
        str(save_json_script),
    ]

    print(f"Starting mitmproxy...")
    print(f"  Listening on port: {LISTEN_PORT}")
    print(f"  Reverse proxy to: {upstream_url}")
    print(f"  Using script: {save_json_script}")
    print("-" * 60)

    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        print("\nShutting down mitmproxy...")
    except FileNotFoundError:
        print("Error: mitmproxy not found. Please install it first.")
        print("  pip install mitmproxy")
        sys.exit(1)


def main():
    print("Checking availability of llama.cpp servers...")
    print("-" * 60)

    # Check PC URL first
    print(f"Checking PC ({PC_URL})...", end=" ")
    pc_available = is_url_available(PC_URL)
    print("✓ Available" if pc_available else "✗ Not available")

    # Check MAC URL
    print(f"Checking Mac ({MAC_URL})...", end=" ")
    mac_available = is_url_available(MAC_URL)
    print("✓ Available" if mac_available else "✗ Not available")

    print("-" * 60)

    # Decide which URL to use
    if pc_available:
        selected_url = PC_URL
        print("Selected: Windows PC")
    elif mac_available:
        selected_url = MAC_URL
        print("Selected: Mac Mini M1")
    else:
        print("Error: Neither PC nor Mac server is available!")
        print(f"  PC URL:  {PC_URL}")
        print(f"  Mac URL: {MAC_URL}")
        print("\nPlease ensure one of the llama.cpp servers is running.")
        sys.exit(1)

    print()
    start_mitmproxy(selected_url)


if __name__ == "__main__":
    main()
