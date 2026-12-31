#!/usr/bin/env bash
set -euo pipefail

# TubeDesk Desktop — 1-Command Installer for macOS & Linux
# Usage: chmod +x install.sh && ./install.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

OS_NAME="$(uname -s)"
case "$OS_NAME" in
  Darwin) PLATFORM_LABEL="macOS" ;;
  Linux)  PLATFORM_LABEL="Linux" ;;
  *)
    echo "Unsupported OS: $OS_NAME. On Windows, use TubeDesk-Setup-x64.exe."
    exit 1
    ;;
esac

echo "==> TubeDesk installer ($PLATFORM_LABEL)"

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is required (3.11 or newer)."
  if [ "$OS_NAME" = "Darwin" ]; then
    echo "Install with Homebrew: brew install python@3.12"
  else
    echo "Install on Debian/Ubuntu: sudo apt update && sudo apt install -y python3 python3-venv python3-pip"
  fi
  exit 1
fi

PY_OK="$(python3 -c 'import sys; print("1" if sys.version_info >= (3, 11) else "0")')"
if [ "$PY_OK" != "1" ]; then
  PY_VER="$(python3 -c 'import sys; print(sys.version.split()[0])')"
  echo "ERROR: Python 3.11+ is required (found $PY_VER)."
  if [ "$OS_NAME" = "Darwin" ]; then
    echo "Install with Homebrew: brew install python@3.12"
  else
    echo "Install Python 3.11+ via your package manager or pyenv."
  fi
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "WARNING: system ffmpeg not found on PATH."
  if [ "$OS_NAME" = "Darwin" ]; then
    echo "  Recommended: brew install ffmpeg"
  elif command -v apt >/dev/null 2>&1; then
    echo "  Recommended: sudo apt update && sudo apt install -y ffmpeg"
  elif command -v dnf >/dev/null 2>&1; then
    echo "  Recommended: sudo dnf install -y ffmpeg"
  else
    echo "  Recommended: install ffmpeg via your OS package manager."
  fi
  echo "  (Continuing — imageio-ffmpeg will also be installed in .venv.)"
else
  echo "    Found ffmpeg: $(command -v ffmpeg)"
fi

if [ ! -d ".venv" ]; then
  echo "==> Creating virtual environment (.venv)"
  python3 -m venv .venv
else
  echo "==> Reusing existing virtual environment (.venv)"
fi

VENV_PY="$SCRIPT_DIR/.venv/bin/python"
echo "==> Upgrading pip & installing dependencies"
"$VENV_PY" -m pip install --upgrade pip
"$VENV_PY" -m pip install -r requirements.txt

echo "==> Running headless self-check"
QT_QPA_PLATFORM=offscreen \
TUBEDESK_SKIP_WIZARD=1 \
TUBEDESK_DISABLE_TELEMETRY=1 \
  "$VENV_PY" main.py --self-check

cat > "$SCRIPT_DIR/run_tubedesk.sh" << 'EOF'
#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$DIR/.venv/bin/python" "$DIR/main.py" "$@"
EOF
chmod +x "$SCRIPT_DIR/run_tubedesk.sh"

echo ""
echo "TubeDesk is ready on $PLATFORM_LABEL!"
echo "Launch anytime with: ./run_tubedesk.sh"
