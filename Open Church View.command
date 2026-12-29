#!/bin/zsh

cd -- "${0:A:h}" || exit 1

python="backend/.venv/bin/python"
if [[ ! -x "$python" ]]; then
  print -u2 "Church View's Python environment is missing. See the Setup section in README.md."
  read '?Press Return to close this window...'
  exit 1
fi

exec "$python" -m backend.desktop
