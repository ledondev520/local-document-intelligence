#!/bin/zsh
cd -- "${0:A:h}" || exit 1
desktop_root="$HOME/Library/Application Support/LDIDesktop"
if [[ -f "$desktop_root/active" ]]; then
  if ! docker info >/dev/null 2>&1; then
    print 'Bitte Docker Desktop starten und anschließend diesen Starter erneut öffnen.'
  elif docker compose --env-file "$desktop_root/desktop.env" -f infra/desktop/compose.yaml -f "$desktop_root/models.yaml" up -d; then
    print 'LDI läuft als Docker-Stack. Start und Stopp sind auch in Docker Desktop möglich.'
    open 'http://127.0.0.1:8092/'
  fi
elif [[ ! -x .venv/bin/python ]]; then
  print 'Die Repo-.venv fehlt. Bitte zuerst die Projektinstallation abschließen.'
else
  .venv/bin/python -m ldi.launcher
fi
print '\nZum Schließen dieses Fensters Enter drücken.'
read -r
