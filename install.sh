#!/bin/bash
# Quick install script for Papyrus

set -e

cd "$(dirname "$0")"

# Detect Python
if command -v python3 &> /dev/null; then
    PYTHON=python3
elif command -v python &> /dev/null; then
    PYTHON=python
else
    echo "Error: Python not found"
    exit 1
fi

echo "Using Python: $($PYTHON --version)"

# An explicit agent requests the isolated CLI + Skill install.
if [ "$#" -gt 0 ]; then
    exec "$PYTHON" install.py "$@"
fi

# Preserve the original CLI-only developer installation.
$PYTHON -m pip install -e .

echo ""
echo "✅ Installation complete!"
echo ""
echo "Test it:"
echo "  papyrus --help"
echo ""
echo "Install heavy path support (optional):"
echo "  $PYTHON -m pip install -e '.[heavy]'"
