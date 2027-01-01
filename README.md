# Local Document Intelligence (LDI)

LDI verarbeitet PDFs lokal, macht erkannte Angaben mit Textbelegen prüfbar und
überträgt freigegebene Metadaten an Paperless. Dazu gehören Dokumentprüfung,
Taxonomiepflege, belegte Dokumentbefragung, OCR-Labor und Administration.

**Optionaler OCR-Dienst für macOS mit Apple Silicon** · [Installer und Updates](docs/mac-ocr.md) · [Mac-Paket herunterladen](https://github.com/pipedreams-zz/local-document-intelligence/releases/download/v0.1.0-alpha.2/LDI-Mac-OCR-1.zip)

**Status: Testphase / Release-Kandidat.** Prüfe bei jeder Installation die Einrichtung und die
vollständige Wiederherstellung in der Zielumgebung.
Ein erfolgreiches Software-Testprogramm ist keine OCR-Qualitätsgarantie.

## Installation

[GitHub → Portainer: versionierten Stack ausrollen](docs/github-portainer.md).


- **Portainer, neue Installation:** [Ein Stack mit automatischer Einrichtung](docs/portainer-einfach.md).
- **Docker / vorhandene Hostordner:** [Schnellstart ohne Python auf dem Host](docs/docker-schnellstart.md).
- **macOS:** [Lokaler Starter](docs/desktop-start.md).
- **Apple OCR im Netzwerk:** [Mac-Dienst und HTTPS-Anbindung](docs/portainer-traefik-apple-ocr.md).

Das Docker-Paket enthält Weboberfläche, Worker und Inbox-Scanner. Paperless und
ein OpenAI-kompatibler Modellserver werden separat angebunden. Versionierte Images werden über GitHub Actions gebaut und in der
[Container Registry](https://github.com/pipedreams-zz/local-document-intelligence/pkgs/container/local-document-intelligence) bereitgestellt.
Nur erfolgreich abgeschlossene, freigegebene Versionen verwenden; alternativ lokal bauen.

Für die portable Einzelinstanz liegt SQLite persistent im privaten Datenordner.
PostgreSQL wird ebenfalls unterstützt. Die portable Konfiguration ist kein
Mehrinstanz- oder Clusterbetrieb. Die Webanmeldung ist für ein vertrautes
Betreiberkonto ausgelegt, noch kein Mehrbenutzer-SSO.

## OCR und Modelle

Die Administration bietet versionierte OCR-Profile mit Prüfung der installierten
Voraussetzungen. Apple Vision benötigt einen Mac (lokal oder über den separaten
OCR-Dienst). Docling/Tesseract ist die Linux-Basis; Paddle-Profile sind experimentell.
Siehe [OCR-Profile](docs/ocr-profile.md).

Softwareinstallation und Modellbereitstellung sind getrennt. Weder Start noch
Profilwechsel laden Modellgewichte automatisch herunter. Für Docling müssen
passende lokale Layout-/Tabellengewichte bereitgestellt werden. Semantische Suche
benötigt ein eingerichtetes Embedding-Modell.

## Entwicklung und synthetische Tests

Python 3.12 und uv:

```sh
uv venv --python python3.12 .venv
uv sync --locked --extra ocr
.venv/bin/pytest -q -m 'not live'
.venv/bin/ldi --help
```

Die Lockdatei pinnt Paketversionen. Tests verwenden synthetische Daten; echte
OCR-/Modellqualität, Paperless-Rechte und Netzwerkzugriff werden separat geprüft.

## Dokumentation

- [Konfiguration](docs/configuration.md), [Architektur](docs/architecture.md)
- [Dokumentprüfung](docs/review-ui.md), [Taxonomie](docs/taxonomy-v2.md)
- [Dokumentbefragung](docs/knowledge-ui.md), [Hermes](docs/hermes-setup.md)
- [Sicherheit](docs/security.md), [Anmeldung](docs/web-login.md)
- [Backup und Wiederherstellung](docs/backup-restore.md)
- [Release-Vorbereitung](docs/release-vorbereitung.md)

Paperless bleibt das Archiv. LDI verwendet dessen API und eine persistente Outbox.
Ein unklarer Upload-Ausgang führt nicht zu einem blinden Wiederholungsupload.
Modellausgaben sind Vorschläge; Freigaben erfolgen durch eine berechtigte Person.

## Lizenz

Eigener LDI-Code: [MIT](LICENSE). Übernommene Paperless-Templates einschließlich
ihrer Anpassungen bleiben GPLv3. [Herkunft und Lizenzhinweise](THIRD_PARTY_NOTICES.md).
Modelle und separat installierte Abhängigkeiten behalten ihre eigenen Lizenzen.
