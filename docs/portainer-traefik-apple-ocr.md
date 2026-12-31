# Serverbetrieb: HAProxy, Traefik, Anmeldung und Apple OCR

## Zugriffsweg

Browser → HTTPS/HAProxy → HTTP/Traefik (`web`, Netzwerk `proxy`) → LDI:8080.
Das entspricht der bereitgestellten Proxy-Struktur. Der LDI-Stack verändert
weder HAProxy noch Traefik. In HAProxy müssen DNS-Name, gültiges Zertifikat,
HTTPS-Weiterleitung und Backend-Zuordnung bereits passend eingerichtet werden.
Port 80 des Docker-Hosts sollte nur von HAProxy erreichbar sein. Das bestehende
Traefik-Dashboard gehört nicht zur LDI-Anmeldung und wird hier nicht verändert.

`infra/portable/portainer-stack.yml` ist ein **separater** Portainer-Stack.
Er verwendet das vorhandene externe Netz `proxy`, veröffentlicht keine
LDI-Hostports und setzt kein eigenes Traefik-TLS voraus. Der Docker-Provider
bleibt bei der bestehenden Konfiguration. Keine Docker-Socket-Freigabe an LDI.
Das Image zuerst auf dem Zielhost bauen oder separat auf ihn übertragen;
Portainer veröffentlicht oder baut dieses lokale Image nicht automatisch.

## Neue Installation

```sh
.venv/bin/python scripts/init_portable.py \
  --destination "$HOME/ldi-portable" \
  --chat-base https://models.example.test/v1 \
  --chat-model EXACT_EXISTING_MODEL_ID \
  --public-origin https://ldi.example.test \
  --apple-ocr-url https://ocr.example.test:8094

docker build -f infra/portable/Dockerfile -t ldi-portable:local .
```

Die Beispielnamen ersetzen. `public_origin` in der privaten `server.yaml` muss
exakt zum späteren Browser-Ursprung passen. Für vorhandene Installationen die
Konfiguration manuell ergänzen; das Einrichtungsskript überschreibt nichts.
In Portainer diese Stackvariablen setzen:

- `LDI_HOST`: öffentlicher DNS-Name ohne Schema/Pfad
- `LDI_HOME`: absoluter privater Datenordner auf dem Docker-Host
- `LDI_UID`, `LDI_GID`: Besitzer der privaten Ordner (kein Root nötig)
- `LDI_IMAGE`: vorhandenes Image, z.B. `ldi-portable:local`

Danach den Inhalt von `infra/portable/portainer-stack.yml` als eigenen Stack
verwenden. Nicht mit dem alten localhost-Compose-Stack gleichzeitig auf dieselben
Daten starten. `public_origin` aktiviert den gemeinsamen Webdienst auf Port 8080.
Ohne diese Einstellung startet das bisherige lokale Drei-Port-Verfahren.

## Anmeldung und Berechtigungen

Eine gemeinsame, private Administrator-Anmeldung schützt `/`, `/ask`, `/taxonomy`,
`/admin` und `/ocr`. Das ist bewusst **ein vertrautes Betreiberkonto**, noch kein
Mehrbenutzer-/SSO-System. Die Dokumentprüfung verwendet intern weiterhin die
Review-Rolle; Administration ausschließlich die Operator-Rolle. Sichtbare
Dokumentbereiche werden durch deren konfigurierte Domains begrenzt.

Einrichtungscode in der privaten Portainer-Containerkonsole abrufen:

```sh
python -m ldi.container_runtime --setup-token
```

Dann `https://DEIN_LDI_HOST/login#setup=DEIN_CODE` öffnen und ein Passwort mit
mindestens zwölf Zeichen setzen. Der Code wird danach ungültig. Bestehende
Installationen behalten ihr bereits gesetztes Passwort. Das Passwort wird als
scrypt-Hash gespeichert; Sitzungen nur als Hash mit zwölf Stunden Gültigkeit.
Cookies sind bei konfiguriertem HTTPS-Ursprung `Secure`, `HttpOnly` und
`SameSite=Strict`. Schreibaktionen prüfen den exakten Origin. Fremde Hosts,
gefälschte Forwarded-Header und wiederverwendete Einrichtungscodes gewähren
keinen Zugang. Fehlversuche werden begrenzt. Abmelden widerruft die Sitzung.

LDI leitet seinen erlaubten Ursprung **nicht** aus frei gelieferten
Forwarded-Headern ab. TLS endet in dieser Topologie bei HAProxy; dessen interne
Verbindung zum Docker-Host muss entsprechend geschützt und beschränkt sein.
Die Agenten-API bleibt unabhängig: Hermes erhält nur einen eigenen `read`-Token,
keinen Browser- oder Operator-Zugang. Kein automatischer HTTP-/TLS-Fallback.

## Apple OCR auf einem separaten Mac

Apple Vision muss auf macOS laufen. Der Modellserver auf demselben Mac wird
nicht umkonfiguriert. Apple OCR ist ein eigener Prozess auf einem eigenen Port,
standardmäßig 8094. Host/IP und Port sind über `apple_ocr_url` konfigurierbar.
Als URL entweder einen DNS-Namen oder eine IP mit passendem Zertifikat verwenden.
Ein IP-Aufruf benötigt diese IP im Subject Alternative Name des Zertifikats.

1. Quellcode und Repo-.venv auf dem Mac bereitstellen (`uv sync --locked --extra ocr`).
2. Vorhandene Docling-Modelle nutzen. Kein Startvorgang lädt Modelle herunter.
3. Die vom Einrichtungsprogramm erzeugte private Datei `config/apple-ocr.token`
   geschützt auf den Mac übertragen, Dateimodus 600 beibehalten.
4. Private Dienstkonfiguration erzeugen:

```sh
.venv/bin/python scripts/init_apple_ocr.py \
  --destination "$HOME/.config/ldi-apple-ocr" \
  --models /ABSOLUTER/PFAD/ZU/VORHANDENEN/DOCLING-MODELLEN \
  --token-file /PRIVATER/PFAD/apple-ocr.token
```

5. Mit eigenem TLS-Zertifikat starten:

```sh
export LDI_CONFIG="$HOME/.config/ldi-apple-ocr/server.yaml"
.venv/bin/python -m ldi.apple_ocr --host 0.0.0.0 --port 8094 \
  --cert /PRIVATER/PFAD/server-chain.pem --key /PRIVATER/PFAD/server-key.pem
```

Der Prozess läuft zunächst im Terminal; für dauerhaften Betrieb kann dieser
Befehl in einen eigenen launchd-Dienst übernommen werden. Keine bestehenden
llama.cpp-/Hermes-Dienste ersetzen. Die Mac-Firewall sollte Port 8094 auf den
Docker-Host beschränken. Das separate lange Token wird für **jede** OCR-Anfrage
geprüft, auch für Status und Ergebnisse. LAN-Bindung ohne TLS wird verweigert.

Auf der LDI-Seite müssen `ocr_engine: apple`, `apple_ocr_url`,
`apple_ocr_token` und der HTTPS-Ursprung in `remote_allowlist` gesetzt sein.
Bei privater CA deren Zertifikat nach `config/apple-ocr-ca.pem` kopieren und
`apple_ocr_ca: /config/apple-ocr-ca.pem` setzen. Zertifikatprüfung bleibt aktiv.
Für Tesseract explizit `ocr_engine: tesseract` wählen; es gibt keinen stillen
Wechsel bei Ausfall des Macs. Standard- und Ganzseiten-OCR im Labor verwenden
die konfigurierte Engine. Granite bleibt ein gesonderter lokaler Labortest.

## Aufträge, Daten und Timeout-Verhalten

Vor Übertragung speichert LDI den Auftrag in `data/apple-ocr-outbox/`. Auf dem Mac
werden PDF und Status unter `data/apple-ocr-jobs/` gesichert. Die Auftragskennung
hängt von Dokument-ID, PDF-Prüfsumme, Generation, Sprachen und OCR-Modus ab.
Der Server prüft die PDF-Prüfsumme und verarbeitet höchstens einen Auftrag
zeitgleich, bei maximal vier wartenden/laufenden Aufträgen.

Text, Tabellen und Quellenpositionen kommen als strukturierte Extraktion zurück.
LDI prüft Dokument-ID, Prüfsumme und Generation jeder Quelle vor Übernahme.
Nach einem Timeout wird derselbe Auftrag per Statusabfrage abgeglichen. Ist ein
möglicherweise übertragener Auftrag nicht auffindbar, stoppt LDI mit Prüfbedarf;
kein blinder Neu-Upload. Nach einem Mac-Dienstabbruch werden unterbrochene Aufträge
als fehlgeschlagen markiert, nicht automatisch neu ausgeführt. Eine bewusst
angestoßene neue Dokumentgeneration erzeugt einen neuen Auftrag.

PDF-Arbeitskopien werden nach Abschluss/Fehler gelöscht. Ergebnisse und
Auftragsmetadaten bleiben zur Klärung von Timeouts erhalten und enthalten private
Dokumentinhalte: Mac-Datenverzeichnis schützen und sichern. Eine automatische
Löschfrist ist noch nicht implementiert; beim manuellen Aufräumen zuerst
abgeschlossene LDI-Übernahme sicherstellen. Die Desktop-Stack-Backup-Funktion
sichert diesen separaten Mac-Dienst nicht automatisch mit.

## Abnahme vor regulärer Nutzung

Zuerst synthetische PDF: HTTPS-Anmeldung, alle Navigationen, Administration,
Mac-Erreichbarkeit mit Zertifikatprüfung, OCR-Text und Quellenpositionen prüfen.
Dann Mac-Dienst unterbrechen und prüfen, dass Status/Prüfbedarf statt stillem
Tesseract-Fallback erscheint. Modellserver, Paperless-Rechte und Wiederherstellung
separat abnehmen. Die Konfiguration in diesem Repo startet keine externen Dienste.
