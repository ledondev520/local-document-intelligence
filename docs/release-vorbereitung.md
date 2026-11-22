# Öffentlichen Release vorbereiten

Die private Betriebsinstallation und ihre Git-Historie werden nicht veröffentlicht.
Der Export ist ein separater Quellstand mit neuer öffentlicher Historie.
Das öffentliche Repository wird ausschließlich aus dem bereinigten Export
befüllt; die private Git-Historie wird nicht übertragen.

## Reproduzierbarer Export

Aus dem lokalen Arbeitsbaum mit Repo-.venv:

```sh
.venv/bin/python scripts/export_public.py \
  --destination /NEUER/ORDNER/ldi-public \
  --private-config /PRIVATER/PFAD/server.yaml
```

Das Ziel darf noch nicht existieren. Der Export enthält nur erlaubte
Quellverzeichnisse und Rootdateien aus dem Git-Inventar einschließlich nicht
ignorierter neuer Dateien. Betriebsberichte, .git, private Konfiguration,
Modelle, Datenbanken und Laufzeitverzeichnisse werden ausgeschlossen.
Symlinks und unbekannte Binärdateien werden abgewiesen.

Die Prüfung sucht nach persönlichen Mac-Pfaden, privaten Schlüsseln, bestimmten
Provider-Tokenmustern und URLs mit Zugangsdaten. Zusätzlich werden konfigurierte
Secrets lokal abgeglichen, ohne Werte auszugeben. PDF-Fixtures werden bytegenau
gegen einen neu ausgeführten synthetischen Generator geprüft.
EXPORT-MANIFEST.json enthält SHA-256-Prüfsummen des exportierten Inhalts.

Das ersetzt keine umfassende Sicherheitsprüfung: unbekannte frühere Secrets,
personenbezogene Freitexte und Schwachstellen können von Mustern unentdeckt bleiben.
Der Export enthält keine alte Historie; diese muss deswegen nicht bereinigt oder
in der laufenden Installation verändert werden.

## Noch vor dem öffentlichen Release

- Den konkreten Export nochmals manuell prüfen, öffentliche Autorenidentität festlegen.
- Den Image-Build und Start auf Linux/AMD64 separat abnehmen (ARM64 allein genügt nicht).
- Büro-Test mit tatsächlichem Proxy, Mac-OCR, Modellserver und Paperless durchführen.
- Backup und Restore in einer getrennten Installation prüfen.
- Abhängigkeiten und Image mit einem geeigneten Schwachstellen-/Lizenzscanner prüfen.
- GitHub-Repo, automatisierte Tests und versionierte Registry-Images einrichten.
- Release als Testversion kennzeichnen und bekannte Einschränkungen nennen.

Das Basisimage ist noch groß: transitive PyTorch/CUDA-Pakete werden über die
bestehende Lockdatei installiert. Ein schlankes, separat geprüftes CPU-Profil
ist eine weitere Verbesserung, kein bereits erfülltes Merkmal.

Die MIT-Lizenz gilt für eigenen Code. Die GPLv3-Paperless-Templates und sonstige
Fremdlizenzen bleiben ausdrücklich gekennzeichnet; Modellgewichte sind nicht
Bestandteil des Exports. Die Oberfläche ist für ein vertrautes Betreiberkonto
ausgelegt. Mehrbenutzer-SSO und ein vollständiger browserbasierter
Einrichtungsassistent sind noch nicht enthalten.
