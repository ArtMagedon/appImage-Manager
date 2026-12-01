#!/bin/sh
set -eu
export PYTHONPATH="/app/share/appimage-manager${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m appimage_manager "$@"
