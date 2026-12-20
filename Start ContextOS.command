#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
echo "Keep Terminal open while using ContextOS. Press Control+C here to stop."
echo "If needed, visit http://127.0.0.1:8765/"
if [ -f app/contextos.py ]; then
    python="./runtime/$(uname -m)/bin/python3.13"
    if [ ! -x "$python" ]; then
        echo "Runtime unavailable. Extract the full macOS ZIP using Finder."
        exit 1
    fi
    exec "$python" -E -s -B app/contextos.py --open
fi
if [ -f contextos.py ] && command -v python3 >/dev/null 2>&1; then
    exec python3 -B contextos.py --open
fi
echo "For the source version install Python 3.11 or newer, or download the Mac ZIP."
exit 1
