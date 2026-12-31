# Export- und Docker-Prüfung vom 22. November 2026

## Umfang

Ein separater Quellstand ohne alte Git-Historie wird mit
`scripts/export_public.py` erzeugt. Kein Remote eingerichtet, kein Push,
keine Veröffentlichung. Die private Betriebsinstallation bleibt getrennt.

Geprüft werden erlaubte Quellverzeichnisse einschließlich neuer, nicht ignorierter
Dateien. Private Betriebsberichte und Konfigurationen, Dokumentdaten,
Modellgewichte und Laufzeitverzeichnisse sind ausgeschlossen. Die enthaltenen
PDF-Fixtures stimmen bytegenau mit dem synthetischen Generator überein.
Der Export enthält eine SHA-256-Dateiliste in `EXPORT-MANIFEST.json`.

Der Secret-Abgleich wurde gegen die aktuelle private LDI-Serverkonfiguration
durchgeführt, einschließlich Tokens und Passwortanteilen von Verbindungs-URLs.
Keine Werte wurden in Berichte geschrieben. Die Musterprüfung ergab nach
Prüfung der expliziten Beispiel-/Generator-Ausnahmen keine offenen Treffer.
Die zusätzliche Suche nach ausgewählten privaten Namen, internen Domains und
Rechnerpfaden ergab keine Treffer im Exportinventar. Ein vermeintlicher
IPv4-Treffer war eine Paketversionsnummer in der Lockdatei.

## Änderungen am Paket

- Öffentliche Anleitung von internen Betriebsprotokollen getrennt.
- Veraltete Angaben zu Docling, Datenbank und Ersteinrichtung korrigiert.
- Einrichtung auch über `python -m ldi.portable_setup` im Container.
- Separater Setup-Compose-Dienst ohne Netzwerkzugriff.
- OCR-Profile in der Administration; Wechsel nur für Operatoren bei pausierter
  Verarbeitung und leerer Warteschlange.
- Keine Änderung bestehender Reviewwerte, kein automatischer Modell-Download.
- Die aktuelle Docling-Option `OcrMode.FULL_PAGE` ersetzt den veralteten Parameter.

## Tatsächliche Containerprüfung

Linux/ARM64-Image aus dem aktuellen Quellstand erfolgreich gebaut:
`ldi-release-test:20261122`,
Image-ID `sha256:576f1cb4ea60835ffcbee06cd4765be1ecef3b094296ad81f2fe53dfa61bfd83`.
Unkomprimierte Größe etwa 10,1 GB; kein schlankes CPU-Image.

Mit ausschließlich synthetischer Konfiguration in einem temporären Datenordner:

- Einrichtung ohne Netzwerk; Konfigurationsdatei mit Modus 600.
- Zweite Einrichtung abgewiesen; bestehende Konfiguration unverändert.
- Migrationen und Containerstart erfolgreich.
- Anonymer Zugriff auf Administration abgewiesen.
- Einmalige Passwort-Einrichtung und Anmeldung erfolgreich.
- Dokumentprüfung, Administration, OCR-Labor, Befragung und Taxonomie erreichbar.
- Sieben OCR-Profile geladen. Ohne Modelle/Mac waren diese korrekt nicht verfügbar.
- Speichern eines nicht verfügbaren Profils auch serverseitig abgewiesen.
- Testcontainer anschließend beendet und entfernt.

Das war ein echter Container-/Anmeldungstest, aber kein neuer OCR-Qualitätsvergleich
und keine Live-Abnahme der externen Dienste. Synthetische Softwaretests prüfen
zusätzlich Profilwechsel, Berechtigungen, Quellenherkunft und Erhalt manueller Werte.
Ruff, Mypy und die JavaScript-Prüfungen sind bestanden. Die abschließende
Exportsuite umfasst 219 synthetische Tests; sieben Live-Tests bleiben ausgeschlossen.

## Grenzen und nächste Abnahme

Keine allgemeine Garantie der Geheimnisfreiheit oder vollständige
Schwachstellen-/Lizenzprüfung aller Abhängigkeiten. Der eigene Code steht unter
MIT; die gekennzeichneten Paperless-Templates bleiben GPLv3.

Offen bleiben Linux/AMD64, die reale Anbindung von Proxy, Mac, Modellserver und Paperless,
ein vollständiger Restore am Zielstandort und ein gesonderter
Abhängigkeits-/Image-Sicherheitsscan. Erst danach sollte die öffentliche
Testversion freigegeben werden. Siehe `release-vorbereitung.md`.
