# Docker-Prüfung vom 23. Oktober 2026

## Synthetische Tests und statische Prüfung

- 162 Tests bestanden, sieben Live-Tests bewusst ausgeschlossen.
- Ruff erfolgreich; Mypy erfolgreich für 41 Quelldateien.
- Neue Tests: private Erstkonfiguration, keine Überschreibung, TLS-Anforderung,
  OCR-Engine im Verarbeitungsfingerprint und Weitergabe an den isolierten Converter.
- Lockdatei: nur Plattformbedingung für ocrmac ergänzt, keine Paketversion verändert.
- Compose-Konfiguration erfolgreich validiert.

## Tatsächlich ausgeführter Container-Test

- Image für Linux/ARM64 gebaut; Windows/Linux-AMD64-VM noch nicht live abgenommen.
- Auf separaten Loopback-Testports gestartet, bestehende Dienste nicht verändert.
- SQLite-Migrationen und Start aller drei Oberflächen erfolgreich.
- Einmalige Passwort-Einrichtung und anschließende Anmeldung erfolgreich.
- Dokumentprüfung, Befragungsseite, Taxonomie, OCR-Labor und Administration HTTP 200.
- Anonymer Zugriff HTTP 401; fremder Hostname HTTP 400.
- Echter Docling-/Tesseract-Durchlauf mit einer synthetischen PDF erfolgreich:
  sechs Quellen, 92 Markdown-Zeichen. Vorhandene Modelle readonly eingebunden,
  Testcontainer ohne Netzwerkzugang. Keine Modelle heruntergeladen.
- Testcontainer anschließend geordnet beendet und entfernt.

Das mit den vorhandenen gesperrten Abhängigkeiten gebaute Image belegt ungefähr
10,1 GB unkomprimiert. PyTorch bringt unter Linux zusätzliche CUDA-Bibliotheken
mit, auch wenn diese CPU-Konfiguration keine GPU durchreicht. Ausreichenden
Plattenplatz einplanen. Ein gesondert gepinntes schlankeres CPU-Abhängigkeitsprofil
ist nicht Bestandteil dieser ersten Fassung.

## Noch in der Zielumgebung abzunehmen

- Externer Chat-/Embedding-Server mit DNS der Zielumgebung, TLS und Modell-ID.
- Paperless-Übertragung mit den Rechten des dortigen Dienstkontos.
- Ende-zu-Ende-Qualität mit repräsentativen Dokumenten nach synthetischer Erstabnahme.
- Vollständige Wiederherstellung in eine getrennte Installation.

Der erfolgreiche Seitenaufruf der Befragung ist kein Nachweis einer erfolgreichen
Modellantwort. Der OCR-Test ist eine echte Engine-Ausführung mit synthetischen
Daten, keine Qualitätsgarantie für beliebige Rechnungen oder Scans.

## Ergänzung: Proxy-Anmeldung und Apple-OCR-Dienst

- 166 synthetische Tests bestanden (sieben Live-Tests ausgeschlossen), Ruff und
  Mypy für 44 Quelldateien erfolgreich.
- Gemeinsame Oberfläche mit konfiguriertem HTTPS-Ursprung getestet: Secure-/
  HttpOnly-/SameSite-Cookie, Hostprüfung, CSRF, Review-/Operator-Trennung,
  separater Agenten-Token und Sitzungswiderruf.
- Portainer-Stack für das externe Netz `proxy` und EntryPoint `web` validiert.
- Neuer Anwendungscode auf dem zuvor gebauten Linux/ARM64-Basisimage geprüft:
  Anmeldung, fünf Seiten, Review- und Admin-API sowie interne Proxy-Weiterleitung.
  Nur lokale Testports; keine echte HAProxy-/Traefik-Installation verändert.
- Echte Apple-Vision-/Docling-Verarbeitung über einen isolierten HTTPS-Testdienst
  auf dem vorhandenen Mac: synthetische PDF, vier Quellen, überprüftes temporäres
  Testzertifikat; erneute Abfrage identisch. Keine neuen Modell-Downloads.
- Server-Deduplizierung, Authentifizierung, Persistenz, Provenienzprüfung und
  unterbliebener Blind-Retry nach verlorener Antwort mit synthetischen Tests.

Nicht live abgenommen: Mac, dessen Zertifikat/Firewall, DNS der Zielumgebung und die
reale HAProxy-/Traefik-Kette. Die Tests ersetzen diese Standortabnahme nicht.
