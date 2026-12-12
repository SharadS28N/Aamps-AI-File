#!/usr/bin/env bash
# ==============================================================================
# THE SOFTWARICA COMMAND ROOM — PORTABLE ENVIRONMENT SETUP (macOS / Linux)
# Softwarica × Superteam Nepal × AWS SBG
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$PROJECT_ROOT/.venv"

echo "======================================================================"
echo "  ⚡ THE SOFTWARICA COMMAND ROOM: AUTOMATED SETUP (UNIX / MACOS) ⚡"
echo "======================================================================"

# 1. Detect OS
OS_TYPE="$(uname -s)"
echo "[1/5] Detecting Operating System: $OS_TYPE"
if [ "$OS_TYPE" = "Darwin" ]; then
    echo "      Platform: Apple macOS ($(uname -m))"
    AUDIO_PLAYER="afplay (Built-in)"
elif [ "$OS_TYPE" = "Linux" ]; then
    echo "      Platform: Linux ($(uname -r))"
    if command -v paplay >/dev/null 2>&1; then
        AUDIO_PLAYER="PulseAudio paplay"
    elif command -v aplay >/dev/null 2>&1; then
        AUDIO_PLAYER="ALSA aplay"
    else
        AUDIO_PLAYER="ffmpeg/ffplay"
    fi
else
    echo "      Platform: Unix / POSIX compatible"
    AUDIO_PLAYER="standard system player"
fi
echo "      Detected Audio Engine: $AUDIO_PLAYER"

# 2. Check Python 3
echo "[2/5] Checking Python environment..."
if ! command -v python3 >/dev/null 2>&1; then
    echo "❌ Error: python3 could not be found."
    if [ "$OS_TYPE" = "Darwin" ]; then
        echo "   Please install Python 3 via Homebrew: brew install python3"
    else
        echo "   Please install Python 3 via apt: sudo apt update && sudo apt install -y python3 python3-venv python3-pip"
    fi
    exit 1
fi

PY_VER=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "      Python version: $PY_VER (OK)"

# 3. Create or activate Virtual Environment
echo "[3/5] Setting up virtual environment in $VENV_DIR..."
if [ ! -d "$VENV_DIR" ]; then
    python3 -m venv "$VENV_DIR"
    echo "      Created new virtual environment."
else
    echo "      Existing virtual environment found."
fi

# 4. Install Dependencies
echo "[4/5] Installing core dependencies from requirements.txt..."
"$VENV_DIR/bin/pip" install --upgrade pip --quiet
"$VENV_DIR/bin/pip" install -r "$SCRIPT_DIR/requirements.txt" --quiet
echo "      Dependencies installed successfully."

# 5. Generate Root Launcher Script
echo "[5/5] Generating universal executable launcher..."
LAUNCHER="$PROJECT_ROOT/launch_command_room.sh"
cat << 'EOF' > "$LAUNCHER"
#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$DIR/.venv/bin/python" ]; then
    PYTHON_EXE="$DIR/.venv/bin/python"
else
    PYTHON_EXE="python3"
fi
exec "$PYTHON_EXE" "$DIR/start_command_room.py" "$@"
EOF

chmod +x "$LAUNCHER"
chmod +x "$PROJECT_ROOT/start_command_room.py" 2>/dev/null || true

echo "======================================================================"
echo "  ✅ SETUP COMPLETE! READY FOR SOFTWARICA COMMAND ROOM SHOWCASE"
echo "======================================================================"
echo "  To launch the presentation and dual-projector HUD, run:"
echo "      ./launch_command_room.sh"
echo ""
echo "  Or with custom port / options:"
echo "      ./launch_command_room.sh --port 8088 --no-browser"
echo "======================================================================"
