#!/bin/zsh
cd -- "${0:A:h}" || exit 1
if [[ ! -x .venv/bin/python ]]; then
  print 'Die Repo-.venv fehlt. Bitte zuerst die Projektinstallation abschließen.'
else
  .venv/bin/python -m ldi.launcher
fi
print '\nZum Schließen dieses Fensters Enter drücken.'
read -r
