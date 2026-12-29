# LDI auf Docker Desktop

Der lokale Stack `infra/desktop/compose.yaml` benötigt keinen Traefik und bindet
alle Webports ausschließlich an 127.0.0.1. Standardmäßig nutzt er 18091–18093,
damit die native Entwicklungsinstallation auf 8091–8093 parallel erreichbar bleibt.
Beide Installationen müssen vollständig getrennte Datenbanken und Inboxen haben.
Paperless, PostgreSQL und Redis laufen bereits separat und werden nicht dupliziert.

## Neue, getrennte Installation

Die Repo-.venv wird nur zur Ersteinrichtung gebraucht. Beispielwerte ersetzen:

```sh
.venv/bin/python scripts/init_portable.py --destination /PRIVAT/ldi-desktop --chat-base https://MODELLSERVER/v1 --chat-model MODELL-ID
```

Eine private Umgebungsdatei außerhalb des Repos nach `infra/desktop/.env.example`
anlegen. Dann aus dem Repository:

```sh
docker compose --env-file /PRIVAT/desktop.env -f infra/desktop/compose.yaml up -d
docker compose --env-file /PRIVAT/desktop.env -f infra/desktop/compose.yaml exec ldi python -m ldi.container_runtime --setup-token
```

Den Einrichtungscode auf http://127.0.0.1:18093/login verwenden und das Passwort
setzen. Review: http://127.0.0.1:18092; OCR-Labor: http://127.0.0.1:18091.
Keinen `public_origin` setzen: dieser Stack nutzt die lokalen Einzeloberflächen.
Modelle sind separat bereitzustellen; der Start lädt keine Gewichte herunter.

## Start und Stopp

Docker Desktop zeigt den Compose-Stack `ldi-desktop` als Gruppe. Nach der ersten
Einrichtung startet `restart: unless-stopped` den Container mit der Docker Engine,
sofern er nicht explizit gestoppt wurde. Ein bewusst gestoppter Container muss
wieder gestartet werden. Docker Desktop selbst kann in seinen Einstellungen beim
Anmelden gestartet werden. Geordnet stoppen, laufenden OCR-Aufträgen Zeit lassen.
Die Bind-Mount-Daten bleiben auch nach Entfernen des Containers erhalten.

## Mac-Dienste und Übernahme des bisherigen Bestands

Noch keine automatische Migration. `localhost` im Container meint den Container,
nicht den Mac. Die bestehenden lokalen Modell-/Embeddingserver dürfen nicht durch
bloßes Kopieren ihrer Loopback-URLs übernommen werden. Ein separater erreichbarer
HTTPS-Zugang mit Allowlist ist erforderlich; `host.docker.internal` allein löst
weder TLS noch einen ausschließlich an Host-Loopback gebundenen Dienst.

Apple Vision benötigt den separaten nativen OCR-Dienst samt TLS und Token.
Die vorhandenen MLX-Laborprozesse können nicht im Linux-Container laufen; ein
entsprechender Remote-Laboradapter fehlt noch. Ein sofortiger Ersatz der nativen
Installation würde deshalb Funktionen verlieren.

Vor Umschaltung: Endpunkte und Funktionsumfang testen, Backup samt Wiederherstellung
prüfen, Worker/Scanner geordnet anhalten, Datenbank und private Daten konsistent
übernehmen und Pfade anpassen. Nie beide Installationen auf denselben Bestand
schreiben lassen. Native Dienste erst nach erfolgreicher Abnahme ersetzen.

## Teststand vom 28. November 2026

Isolierter Compose-Test mit vorhandenem lokalen Image `ldi-portainer-test:20261122`
bestanden: alle drei Login-Seiten, Passwort-Ersteinrichtung, authentifizierte
Administration und Sitzungserhalt nach Containerneustart. Nur synthetische Daten;
Testcontainer und Testnetz anschließend entfernt. Kein Download, keine Änderung
an der laufenden nativen Installation und kein Test echter OCR/Modellantworten.
Wiederholbar mit einem bereits lokal vorhandenen Image:

```sh
LDI_TEST_IMAGE=ldi-portainer-test:20261122 .venv/bin/python scripts/desktop_smoke.py
```

Testdaten verbleiben im ausgegebenen temporären Ordner zur Fehleranalyse.

## Optionaler Remote-MLX-Weg (Entwicklungsstand)

Der Mac-OCR-Dienst unterstützt zusätzlich den Modus `paddle-mlx`. Client und
Mac-Dienst müssen diesen neuen Stand enthalten; das veröffentlichte Alpha-Image
enthält ihn noch nicht. In der privaten Containerkonfiguration explizit
`mlx_remote: true` setzen, zusätzlich zu `apple_ocr_url`, Token, CA und Allowlist.
Ohne diesen Schalter bleibt MLX lokal und unverändert.

Der Mac braucht die vorhandene separate MLX-Umgebung und Paddle-Modellgewichte.
Modellversion und die Option `paddle_image_ocr` werden mit dem Auftrag übertragen
und in dessen Identität berücksichtigt. Servereigene Laufzeitlimits gelten weiter.
Keine automatische Installation oder Downloads. Bei unklarem Übertragungsausgang
wird über die persistente Outbox abgeglichen, nicht blind neu hochgeladen.

Die Anzeige „konfiguriert“ ist keine Erreichbarkeits- oder GPU-Abnahme. Ein
Fernabbruch ist noch nicht implementiert: die Oberfläche meldet das ausdrücklich,
statt einen erfolgreichen Abbruch vorzutäuschen. Nach einem Client-Timeout kann
der Mac-Auftrag noch laufen und später abgeglichen werden.

Noch offen: echter HTTPS-Container/Mac-Test, native Startverwaltung, abgesicherter
Zugang zu den unveränderten Modellservern und Migration des Bestands. Die
bestehende Installation bleibt bis dahin die Betriebsinstallation.

## TLS-Brücke für unveränderte Mac-Dienste

`python -m ldi.mac_bridge` stellt genau einen fest konfigurierten HTTP-Loopback-Dienst
über HTTPS bereit. Pro Dienst eigener Port und eigenes langes Token. Bestehende
llama.cpp-/Hermes-Prozesse werden weder neu gestartet noch umkonfiguriert.
Private YAML-Datei (Modus 600), beispielsweise für den Modellserver:

```yaml
upstream: http://127.0.0.1:9931
kind: model
token: HIER_EIN_NEUES_ZUFAELLIGES_TOKEN_MIT_MINDESTENS_32_ZEICHEN
upstream_authorization: ''
timeout: 600
max_bytes: 67108864
```

`upstream_authorization` enthält nur bei Bedarf den bisherigen Authorization-Header
des Zieldienstes. Das neue Brückentoken wird nie dorthin weitergeleitet.
Für Paperless `kind: paperless` verwenden, dessen vorhandenen Loopback-Port und
`upstream_authorization: 'Token BESTEHENDES_PAPERLESS_TOKEN'` eintragen. Ein eigener
Prozess pro Brücke vermeidet frei wählbare Proxy-Ziele. Modellrouten sind auf
Models, Chat-Completions und Embeddings beschränkt; Paperless auf `/api/`.

Start mit vorhandenem, passendem TLS-Zertifikat und privatem Schlüssel:

```sh
.venv/bin/python -m ldi.mac_bridge --config /PRIVAT/model-bridge.yaml --cert /PRIVAT/server.pem --key /PRIVAT/server-key.pem --host 0.0.0.0 --port 18095
```

Eine LAN-Bindung nur mit Firewall-Beschränkung und geschützten Tokens betreiben.
Das Zertifikat muss `host.docker.internal` als DNS-SAN enthalten, wenn der
Container diesen Namen verwendet. Den privaten Schlüssel niemals in den Container
kopieren. Die öffentliche CA nach `/config/mac-ca.pem` kopieren und im Core
`remote_ca: /config/mac-ca.pem` setzen. System-CAs bleiben zusätzlich gültig;
Zertifikatprüfung wird nicht deaktiviert. Die Core-URLs beispielsweise auf
`https://host.docker.internal:18095/v1` setzen und den Ursprung in
`remote_allowlist` aufnehmen. `chat_token` ist das neue Brückentoken. Für die
Paperless-Brücke entsprechend `paperless_base` und `paperless_token` setzen.
Apple OCR nutzt weiterhin seine separate CA-Option `apple_ocr_ca`.

Die Brücke puffert größenbegrenzt und ist für die nicht-streamenden LDI-Anfragen
gedacht, nicht als allgemeiner Streaming-Chat-Proxy. Weiterleitungen werden nicht
verfolgt. Bei Verbindungsfehlern wird niemals automatisch wiederholt: Die bereits
vorhandene persistente LDI-Outbox muss unklare Paperless-Schreibausgänge abgleichen.
Keine Zugangsdaten oder Dokumentinhalte im Access-Log.

Abnahme vom 28. November 2026: echter Docker-Container → HTTPS-Brücke auf macOS →
synthetischer Loopback-Server erfolgreich; falsches Token und unbekannte CA
abgewiesen. Kein Test gegen echte Modell-/Paperless-Daten und noch kein
installierter Autostart. Wiederholung:

```sh
LDI_TEST_IMAGE=ldi-portainer-test:20261122 .venv/bin/python scripts/mac_bridge_smoke.py
```

## Lokale Einrichtung: Zwischenstand

Modellserver- und Paperless-Brücke wurden als eigene Benutzer-LaunchAgents
`de.ldi.desktop.model` und `de.ldi.desktop.paperless` eingerichtet. Private
Konfiguration, Zertifikat und Schlüssel liegen außerhalb des Repos. Beide echten
Endpunkte waren aus Docker per geprüftem HTTPS und Token lesend mit HTTP 200
erreichbar. Bestehende Modellserver wurden nicht geändert.

Nach ausdrücklicher Zustimmung wurde auch `de.ldi.desktop.ocr` auf Port 18094
aktiviert. Der Dienst verwendet TLS, Token und den vorhandenen privaten
Datenbereich mit gemeinsamer OCR-Sperre. Ein echter Docker→Mac-Auftrag mit
synthetischer PDF wurde erfolgreich verarbeitet: nicht authentifizierter Zugriff
abgewiesen, Apple-Vision-Text sowie Dokument-ID, Hash und Generation geprüft.
Diese Abnahme umfasst Apple Vision direkt, noch keinen MLX-GPU-Auftrag.
Kein Container-Produktivwechsel erfolgt.
Das Zertifikat läuft nach einem Jahr ab; Erneuerung vor Ablauf einplanen.

## Bestandsübernahme am 29. November 2026

Der native Bestand wurde nach geordnetem Stopp mit der vollständigen
Stack-Sicherung gesichert und in einer separaten SQLite-Datenbank probeweise
wiederhergestellt. Der Desktop-Bestand übernimmt Dokumente, Reviews, Entwürfe,
Outbox und Taxonomie; alle Tabellen werden inhaltlich gegen den Snapshot geprüft.
Web-Anmeldung und semantischer Cache werden mit übernommen. Vorhandene Modelle
werden schreibgeschützt unter ihrem bisherigen Pfad eingebunden, damit die
Identität des Embedding-Caches erhalten bleibt. Keine Modell-Downloads.

Der native Bestand bleibt als Rückfallstand erhalten und pausiert. Nach erfolgreicher
Abnahme wählt der Doppelklick-Starter bei vorhandenem privaten `active`-Marker den
Desktop-Stack. Die Mac-LaunchAgents laufen unabhängig von Docker Desktop;
Apple/MLX-Aufträge können deshalb nach einem Containerstopp noch auf dem Mac
fertig werden und müssen bei erneutem Start anhand der Outbox abgeglichen werden.

Rückfall nur koordiniert: zuerst Desktop-Stack stoppen, seit der Migration entstandene
Änderungen sichern und abgleichen, dann den ursprünglichen Bestand gezielt wieder
freigeben. Niemals durch einfaches Entfernen des Markers zwei Schreiber starten.
Die alte native Konfiguration zeigt weiterhin auf den pausierten Rückfallbestand.

Die vollständige Stack-Sicherung verwendet jetzt den unten beschriebenen
Host-Sicherungsdienst. Der gehärtete Core-Container erhält keinen Docker-Socket.

Abnahme abgeschlossen: 25 Dokumente, 3 Review-Entwürfe und 10 Reviews übernommen;
alle 25 Paperless-Originalprüfsummen bestätigt. Die interne Paperless-Zieladresse
wurde in Links und Outbox umadressiert, ohne Zustände oder Remote-IDs zu ändern.
`paperless_browser_base` hält die Browserlinks unabhängig von der internen
TLS-Brücke auf der bisherigen lokalen Paperless-Adresse.

Docker-Stack `ldi-desktop` aktiv, Webports 8091–8093 und bestehendes Passwort
beibehalten. Desktop-Verarbeitung freigegeben, nativer Datenbankbestand pausiert.
Apple Vision und MLX wurden über Docker mit synthetischen PDFs live getestet;
Embedding-Modell im Container mit synthetischem Text geprüft (384 Dimensionen).
Keine echten Dokumente für diese OCR-Abnahme neu verarbeitet.

## Backup aus der Docker-Administration

Der Core legt Backupaufträge im gemeinsamen privaten Datenordner ab. Ein eigener
Mac-LaunchAgent `de.ldi.desktop.backup` führt sie aus. Kein Docker-Socket und kein
allgemeiner Hostdateisystem-Zugriff im Core. `LDI_BACKUP_HOST=1` aktiviert diesen
Betriebsweg; ohne erreichbaren Hostdienst bleibt der Startknopf deaktiviert.

Der Hostdienst liest eine private YAML-Konfiguration mit `desktop`, `repo`,
`backup_root`, `native_data`, `mac_services` und `secrets`. Nur `backup_root` ist als
Ziel zugelassen und wird in der GUI angezeigt. Änderungen am Ziel erfolgen bewusst
in dieser Hostkonfiguration; der Container kann keinen beliebigen Hostpfad wählen.
Der LaunchAgent benötigt Docker im PATH, auf diesem Mac unter `~/.docker/bin`.

Ablauf: laufende Remote-OCR-Aufträge zunächst abschließen lassen; eigener Core wird
geordnet gestoppt, anschließend Mac-OCR und Paperless. Dann werden SQLite und
LDI-Dateien, Desktop-Konfiguration und Inbox, Mac-Dienstkonfiguration inklusive
Zertifikat/Schlüssel, OCR-Aufträge sowie Paperless-Datenbank und -Volumes gesichert.
Vorher laufende Dienste werden wieder gestartet. Bestehende Modellgewichte werden
nicht kopiert. Das Backup enthält private Zugangsdaten und ist unverschlüsselt.

Die Sicherung erhält ein vollständiges SHA-256-Manifest. Ein isolierter
LDI-Restoretest läuft automatisch. „Dateien prüfen“ und „LDI-Restoretest“ in der
GUI werden ebenfalls vom Hostdienst ausgeführt. Das ist weiterhin keine Abnahme
eines vollständigen Paperless-Restores. Abgebrochene Aufträge werden nicht blind
wiederholt; Teilziele bleiben zur Untersuchung erhalten.

Live-Abnahme: vollständiger Backupauftrag über den Admin-API-Pfad erfolgreich,
Manifestprüfung und isolierter LDI-Restore bestanden; nachträgliche Dateiprüfung
über denselben API-Pfad erfolgreich. Das ist getrennt von den synthetischen
Tests und noch keine vollständige Wiederherstellung von Paperless.
