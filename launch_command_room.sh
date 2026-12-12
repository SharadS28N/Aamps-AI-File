#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$DIR/.venv/bin/python" ]; then
    PYTHON_EXE="$DIR/.venv/bin/python"
elif [ -f "/srv/company-storage/openjarvis/src/.venv/bin/python" ]; then
    PYTHON_EXE="/srv/company-storage/openjarvis/src/.venv/bin/python"
else
    PYTHON_EXE="python3"
fi
exec "$PYTHON_EXE" "$DIR/start_command_room.py" "$@"
