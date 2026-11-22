# Einfacher Portainer-Stack

Diese Variante richtet eine **neue** Installation automatisch in einem benannten
Docker-Volume ein. Keine Host-Verzeichnisse, kein Python auf dem Host, kein
separater Setup-Container. Sie ist für Portainer auf Docker Standalone gedacht,
nicht für einen Swarm-Cluster.

## Voraussetzung: Image auf dem richtigen Host

Das Image muss auf dem Zielhost vorhanden sein oder aus der freigegebenen
[GitHub Container Registry](github-portainer.md) kommen. Ein noch laufender
Build oder ein vorhandener Git-Tag allein genügt nicht.
Ein auf einem Mac lokal gebautes Image ist nicht automatisch im Büro verfügbar.
ARM64 und AMD64 sind getrennte Zielarchitekturen.

Für einen lokalen Test aus dem Quellpaket:
```sh
docker build -f infra/portable/Dockerfile -t ldi-office:portainer .
```

Das ist vorerst der einmalige vorbereitende Schritt. Mit einem späteren
versionierten Registry-Image entfällt der lokale Build beim Endnutzer.

## 1. Stack in Portainer anlegen

**Stacks → Add stack → Web editor**, Name beispielsweise `ldi`.
Inhalt von `infra/portable/portainer-easy.yml` einfügen.

Unter **Environment variables** setzen:

| Variable | Wert |
|---|---|
| `LDI_IMAGE` | Vorhandenes Image, z. B. `ldi-office:portainer`; später Registry-Tag |
| `LDI_HOST` | Eigener Browserhostname ohne https:// |
| `LDI_CHAT_BASE` | HTTPS-Adresse des vorhandenen Modellservers, mit /v1 |
| `LDI_CHAT_MODEL` | Exakte Modell-ID dieses Servers |

Optional:
- `LDI_CHAT_TOKEN`: falls der Modellserver Authentifizierung verlangt.
- `LDI_PROXY_NETWORK`: bestehendes Proxy-Netzwerk; Standard `proxy`.
- `LDI_PAPERLESS_BASE` und `LDI_PAPERLESS_TOKEN`: HTTPS-Ursprung und Dienstkonto-Token.
- `LDI_APPLE_OCR_URL` und `LDI_APPLE_OCR_TOKEN`: HTTPS-Adresse und vorhandenes
  gemeinsames Token des Mac-Dienstes. Damit wird Apple Vision direkt gewählt.

Adresse und Token eines optionalen Dienstes jeweils gemeinsam setzen.
Geheimnisse gehören nur in die private Portainer-Konfiguration, nie in Git.
Bei interner Zertifizierungsstelle muss deren CA zusätzlich bereitgestellt
werden; Zertifikatprüfung wird nicht abgeschaltet.

Quelle für den Portainer-Ablauf:
[Stacks über Web editor und Umgebungsvariablen](https://docs.portainer.io/user/docker/stacks/add).

## 2. Deploy the stack

Das Volume wird von Docker angelegt. Die Anwendung läuft mit UID/GID 1000,
ohne Root-Rechte, mit schreibgeschütztem Root-Dateisystem. Alle privaten Daten
liegen unter `/state/installation` im Volume `<Stackname>_ldi_state`.

Die Proxy-Variante entspricht der vorhandenen Topologie:
Browser → HTTPS/HAProxy → Traefik-EntryPoint `web` → LDI:8080.
DNS, Zertifikat und die vorgelagerte Proxy-Zuordnung müssen vorhanden sein.
Für Traefik mit eigener TLS-Terminierung sind die Router-Labels anzupassen.
Es werden keine Hostports und kein Docker-Socket freigegeben.

## 3. Passwort setzen

In Portainer beim LDI-Container **Console** öffnen und ausführen:
```sh
python -m ldi.container_runtime --setup-token
```

Den angezeigten einmaligen Code verwenden:
`https://DEIN_HOST/login#setup=DEIN_CODE`.
Eigenes Passwort setzen. Danach normal über dieselbe Adresse anmelden.
Der Code erscheint bewusst nicht automatisch in Containerlogs.

## 4. Erkennung prüfen

Ohne Mac-Dienst verwendet die neue Installation Docling/Tesseract. Dafür fehlen
anfangs noch die separat bereitzustellenden Docling-Modellgewichte:
`/state/installation/models/docling`, inklusive passendem Manifest.
Die Weboberfläche kann bereits laufen, obwohl OCR noch nicht eingerichtet ist.
Es gibt keine automatischen Modell-Downloads.

Mit konfiguriertem Apple-Dienst läuft die OCR auf dem Mac; lokale Docling-Gewichte
im Linux-Container sind für Apple Vision direkt nicht nötig.
Die lokale Verfügbarkeitsanzeige ersetzt keinen Verbindungstest zum Mac.

Unter **Administration → OCR-Pipeline** Verfügbarkeit prüfen und zunächst eine
synthetische PDF testen. Paperless-Rechte und LLM-Antworten getrennt prüfen.

## Updates und Daten

Der Stackname und das Volume müssen bei Updates erhalten bleiben. Ein neues
Image starten; bestehende Konfiguration wird nicht überschrieben, Tokens und
Passwort werden nicht neu erzeugt. Initialisierungsvariablen werden nur beim
ersten Start übernommen. Änderungen an bestehenden Dienstadressen erfolgen
vorerst gezielt in der privaten Konfiguration mit anschließendem Neustart.
Ein abweichender Browserhostname wird beim Start abgewiesen, statt heimlich
die gespeicherte Anmeldungskonfiguration zu ändern.

Vor Updates sichern und laufende Arbeit beenden. Das Volume enthält auch
Zugangsdaten und benötigt ein geschütztes, vorzugsweise verschlüsseltes Backup.
Paperless braucht zusätzlich seine eigene Sicherung. Die bisherige
Desktop-Stack-Sicherung ersetzt keine Sicherung dieses Docker-Volumes.
Volumes beim Entfernen/Neuanlegen eines Stacks nicht löschen.

Der ältere `portainer-stack.yml` mit expliziten Hostverzeichnissen bleibt
verfügbar. Nicht einfach zwischen beiden Dateien wechseln: Ein neues Volume
ist keine Migration bestehender Daten. Bestehende Installationen bleiben auf
ihrer bisherigen Variante, bis eine gezielte Datenübernahme geprüft wurde.
