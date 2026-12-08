#!/bin/zsh
# Double-click to start the Noncha POV Script Factory (opens http://127.0.0.1:7790)
cd "$(dirname "$0")"
exec /usr/bin/env python3 server.py
