#!/bin/bash
# Amberline Terminal launcher for Mac. Double-click this file (or run: bash start.command).
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is not installed. Get it from https://www.python.org/downloads/ then run this again."
  read -r -p "Press Enter to close." _; exit 1
fi
if [ ! -d ".venv" ]; then
  echo "First run: setting things up (about a minute)..."
  python3 -m venv .venv || { echo "Could not create the Python environment."; read -r -p "Press Enter to close." _; exit 1; }
fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --quiet --upgrade pip >/dev/null 2>&1
python -m pip install --quiet --upgrade -r requirements.txt || { echo "Installing packages failed. Check your internet connection."; read -r -p "Press Enter to close." _; exit 1; }
python server.py
