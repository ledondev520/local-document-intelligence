# Runbook

Alle Befehle im Repo ausführen. Die vorhandenen llama.cpp-/Hermes-Prozesse werden
nicht gestartet, gestoppt oder rekonfiguriert. Ein fehlender Dienst wird sichtbar
gemeldet; keine automatische Ersatzinstallation.

## 1. Reproduzierbares Python-Setup

```sh
cd /pfad/zum/localdocumentintelligence
UV_PYTHON_DOWNLOADS=never uv venv --python python3.12 .venv
UV_PROJECT_ENVIRONMENT=.venv uv sync --locked --extra ocr
.venv/bin/python -c 'import sys; print(sys.executable)'
.venv/bin/ruff check src tests migrations scripts integrations
.venv/bin/mypy src/ldi
.venv/bin/pytest -q
```

`sys.executable` muss auf Repo-`.venv` zeigen. Das Lockfile enthält auch optionale OCR-
Abhängigkeiten. Kein globales pip, kein pip --user. OCR-Pakete sind kein Gewichtsdownload.

## 2. Externe Konfiguration und Secrets erzeugen

Neues Ziel wählen; der Generator überschreibt nichts und lehnt das Repo als Ziel ab:

```sh
.venv/bin/python scripts/init_config.py \
  --destination "$HOME/.config/ldi" \
  --data-root "$HOME/Library/Application Support/LocalDocumentIntelligence"
export LDI_CONFIG="$HOME/.config/ldi/server.yaml"
export LDI_CLIENT_CONFIG="$HOME/.config/ldi/operator-client.yaml"
export LDI_SECRETS_DIR="$HOME/.config/ldi/secrets"
```

Der Generator erstellt zufällige getrennte DB-/API-Secrets mit Modus 600. Kein
funktionierendes Standardpasswort ist im Repo hinterlegt. Standarddomäne ist
`unclassified`. Rollen und Domänen bewusst in der externen Serverdatei anpassen.
Für Hermes später ausschließlich `read-client.yaml` verwenden.

## 3. Eigene Infrastruktur

Docker Desktop mit Compose wurde auf ausdrücklichen Nutzerauftrag installiert.
Die Benutzer-CLI liegt unter `$HOME/.docker/bin/docker`; bei Bedarf
`export PATH="$HOME/.docker/bin:$PATH"` setzen. Keine bestehende Infrastruktur
zur Testzweckerfüllung ändern. Siehe [Docker-Schnellstart](docker-schnellstart.md).
Vor Start Ports 8000/5433/8090 prüfen; Alternativen über `LDI_PAPERLESS_PORT`, `LDI_PG_PORT`
und API `--port` wählen und externe Konfiguration entsprechend anpassen.

```sh
docker compose -f infra/compose.yaml config --quiet
docker compose -f infra/compose.yaml up -d db redis paperless
docker compose -f infra/compose.yaml ps
.venv/bin/ldi db upgrade
.venv/bin/ldi doctor
```

Neue leere Volumes sind erforderlich, damit `init-db.sh` die getrennten Rollen/DBs
anlegt. Bestehende Volumes niemals löschen, um eine Initialisierung zu erzwingen.
Kein `docker compose down -v` als Fehlerbehebung. Erwartet: gesunde Compose-Dienste,
LDI-Migration 0003, `doctor` meldet DB und konfiguriertes Chatmodell erreichbar.

Paperless-Admin/Token über die reguläre Paperless-Oberfläche bzw. dokumentierten
`createsuperuser`-Befehl einrichten. Token in `server.yaml` als `paperless_token`
speichern. **Vor Aktivierung** isolierte Upload-/Task-/Downloadtests durchführen.
Danach `paperless_enabled: true`. Optional ein Text-Custom-Field `LDI correlation`
in Paperless anlegen, dessen ID als `paperless_custom_field` setzen. Uploadsyntax ist
versionsgebunden implementiert; die konkrete Instanz muss sie live bestätigen.

Qdrant ist lediglich vorbereitet: `docker compose --profile vectors ...` ist optional.
Es gibt in dieser Version noch kein freigegebenes semantisches Retrieval.

## 4. Docling-Gewichte bewusst separat einrichten

Kein Startbefehl lädt Modelle. Das folgende **explizite Setup** lädt nur Docling-
Layout/TableFormer, keine zusätzlichen Chatmodelle. Es wurde am 10.10.2026 auf Nutzerauftrag ausgeführt und anschließend mit dem
vollständigen Pipeline-Smoke geprüft. Bei erneuter Einrichtung ein neues leeres
Ziel verwenden; Quelle/Revision siehe compatibility.md:

```sh
.venv/bin/python scripts/setup_docling_models.py \
  --destination "$HOME/Library/Application Support/LocalDocumentIntelligence/models" \
  --allow-download
```

Danach Pfad als `docling_artifacts` in der Serverdatei setzen. SHA256-Manifest
archivieren; Laufzeit setzt `HF_HUB_OFFLINE=1` und `TRANSFORMERS_OFFLINE=1` und
`enable_remote_services=False`. Vollständigen Smoke-Test ausführen:

```sh
LDI_DOCLING_ARTIFACTS="$HOME/Library/Application Support/LocalDocumentIntelligence/models" \
  .venv/bin/pytest -q tests/integration/test_live.py::test_full_docling
LDI_LIVE_OCR=1 .venv/bin/pytest -q tests/integration/test_live.py::test_native_mac_ocr
```

Der reine native OCR-Stufentest braucht keine Layoutgewichte. In einer Sandbox kann
Apple Vision ohne Ergebnis bleiben; auf dem normalen macOS-Desktop ausführen.

## 5. Start, Inbox und Status

Je ein Terminal, jeweils `LDI_CONFIG` setzen:

```sh
.venv/bin/ldi api
.venv/bin/ldi worker
.venv/bin/ldi scan --watch
```

Ein OCR- und ein LDI-Chatrequest gleichzeitig. `scan --watch` kombiniert Events mit
regelmäßigem Vollabgleich. Nur stabile `.pdf`-Dateien in der konfigurierten Inbox.
Originalquellen bleiben erhalten. Für einen einmaligen Abgleich:

```sh
.venv/bin/ldi scan
.venv/bin/ldi reconcile
.venv/bin/ldi status DOCUMENT_UUID
```

`DOCUMENT_UUID`/`JOB_UUID` sind Platzhalter durch ausgegebene IDs ersetzen.
Reconciler meldet Orphans/Hashfehler; er löscht keine Daten. Bei fehlenden Artefakten
Original prüfen und kontrolliert neu verarbeiten. Kein manuelles Job-Tabellen-Patching.

## 6. Review und Suche

Clientdatei mit Review- oder Operator-Token verwenden:

```sh
.venv/bin/ldi review list
.venv/bin/ldi review show DOCUMENT_UUID
printf '%s' '{"revision":0,"action":"accept","reason":"Original und Belege geprüft"}' \
  | .venv/bin/ldi review submit DOCUMENT_UUID
.venv/bin/ldi search Rechnung
.venv/bin/ldi ask 'Rechnung'
```

Für `correct` zusätzlich `fields` als vollständiges Proposal mit gültigen Quellen-IDs
über JSON-stdin senden. `reject` erhält bisher bestätigte Werte, setzt Status rejected.
Veraltete Revision gibt 409; Detail neu laden und Änderung erneut beurteilen.
Dokumentdatum und Fälligkeit sind getrennt, unbekannte Werte null, Währung explizit.
Ein Modellvorschlag für eine andere Berechtigungsdomäne darf diese nicht selbst ändern;
Intake-/Domänenkonfiguration muss vorher passend gewählt sein.

Ohne passende freigegebene Treffer liefert Ask Nichtwissen. Eine starke Aussage
benötigt Belege; die Vorhandenheit einer Zitier-ID allein ersetzt keine menschliche
fachliche Prüfung. Volltextsuche ist lexikalisch, kein Synonym-/Vektorretrieval.

## 7. Fehler und kontrollierter Wiederanlauf

```sh
.venv/bin/ldi pause
.venv/bin/ldi retry JOB_UUID
.venv/bin/ldi reindex DOCUMENT_UUID
.venv/bin/ldi resume
```

Pause verhindert neue Claims/Scans, laufende Jobs dürfen sauber abschließen. Retry
funktioniert nur bei failed/needs_review in aktueller Generation. Bei
`outcome_unknown` bleibt die Outbox bestehen: Retry führt zum Abgleich, **nicht** zu
neuem Upload. Nicht eindeutige Treffer bleiben Review. Reindex startet eine neue
Extraktionsgeneration, bewahrt manuelle Werte und archiviert nicht erneut, wenn ein
verifizierter Link existiert. Neue Inhalte brauchen erneut Review.

Stop: Ctrl-C bzw. SIGTERM an ausschließlich die eigenen LDI-Prozesse; Worker beendet
laufende Arbeit innerhalb der Grenzen. SIGKILL/Mac-Schlaf wird über Leases abgefangen.
`infra/worker.plist.example` ist eine nicht aktivierte launchd-Vorlage. Platzhalter
ersetzen, `plutil -lint` prüfen, erst dann bewusst im Benutzer-LaunchAgents-Verzeichnis
installieren. API/Inbox-Watcher benötigen eigene separate Dienste oder Terminalprozesse.

## 8. Live-Abnahme nach Infrastruktursetup

Eine **neue isolierte** Instanz mit eigenem Compose-Projektnamen, eigenen Volumes und
Ports (z.B. Paperless 18000, PostgreSQL 15433) verwenden. Keine Produktionsdaten kopieren.
LDI_TEST_POSTGRES_URL nur auf eine neue leere Datenbank setzen; Test verweigert belegte DBs.

```sh
.venv/bin/pytest -q -m live
# Für gezielte Freischaltung:
LDI_TEST_POSTGRES_URL='postgresql+psycopg://…/ldi_test' \
  .venv/bin/pytest -q tests/integration/test_live.py::test_postgres_migration_and_fts
LDI_TEST_PAPERLESS_CONFIG=/EXTERNAL/isolated-server.yaml LDI_PAPERLESS_ISOLATED=1 \
  .venv/bin/pytest -q tests/integration/test_paperless_live.py
```

DSN-Platzhalter nicht wörtlich verwenden; echte Zugangsdaten aus sicherer externer
Datei in die Umgebung laden, nicht in Shellhistorie schreiben. Der Paperless-Test
verweigert den normalen Port 8000. Skips zählen nicht als bestanden. Anschließend
vollständigen Stack-Backup/Restore und Qualitätsbenchmark durchführen.
