#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q -r requirements.txt

if [ ! -f ".env" ]; then
  python bot.py setup
fi

python bot.py doctor --fast || {
  echo "Doctor found issues. Run: python bot.py setup"
  exit 1
}

python bot.py run "$@"