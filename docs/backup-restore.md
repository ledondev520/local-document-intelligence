# Backup und Wiederherstellung

## Lokale Sicherung über die Administration

LDI mit dem **aktualisierten Doppelklick-Starter** starten. In der Administration
unter **Sicherungen** einen vorhandenen absoluten Zielordner angeben, beispielsweise
`/Volumes/Backup/LDI`. Ein externes Laufwerk muss bereits eingebunden sein. Fehlende
Ordner werden nicht automatisch angelegt; so wird ein fehlendes Laufwerk nicht
unbemerkt durch einen lokalen Ordner ersetzt.

LDI erkennt den vorhandenen Ordner `secrets` neben seiner aktiven Konfigurationsdatei
automatisch. Ein unter „Compose-Zugangsdaten“ angegebener Pfad oder die
Starter-Variable `LDI_SECRETS_DIR` hat Vorrang.
Es werden nur Pfade eingegeben, keine Passwörter. Ohne gültige Angabe wird die
Sicherung vor dem Stoppen abgewiesen. Die Oberfläche meldet den Grund im Verlauf.

**Das lokale Backup enthält Zugangsdaten und ist noch nicht verschlüsselt.**
Nur einen geschützten Datenträger verwenden. Zielverzeichnis erhält Modus 700,
private Konfigurationsdateien Modus 600. Das ersetzt keine Verschlüsselung.
Es wird nichts extern übertragen. Restic, externe Ziele, Aufbewahrungsregeln und
Zeitpläne sind noch nicht implementiert.

### Ablauf

1. Auftrag wird persistent mit eigener ID gespeichert; doppelte aktive Aufträge
   werden abgewiesen. Nach Starter-Abbruch kein automatischer Neuversuch.
2. Docker und der bestehende lokale Compose-Stack `ldi` werden geprüft.
3. Nur eigene native Kindprozesse werden geordnet beendet. Die Weboberflächen sind
   währenddessen nicht erreichbar. Laufende Arbeit erhält Zeit zum Abschluss.
4. Eine exklusive lokale Laufzeitsperre verhindert parallele aktualisierte LDI-
   Einstiegspunkte. Alte, separat gestartete LDI-Prozesse und manuelle Schreiber
   müssen vorher beendet werden: Alte Versionen kennen die Sperre noch nicht.
5. Paperless wird gestoppt; laufende LDI-Jobs verhindern einen Snapshot.
6. Daten und Einstellungen werden in ein neues eindeutiges Ziel geschrieben,
   Prüfsummen berechnet und unmittelbar erneut geprüft.
7. Zuvor laufendes Paperless wird auch bei Sicherungsfehlern wieder gestartet.
   Ein ursprünglich gestopptes Paperless bleibt gestoppt. Native Dienste starten
   erst wieder, wenn sämtliche eigenen Vorgänger beendet sind.

Scheitert die Vorbereitung, bleiben die Dienste aktiv. Bei einer Zeitüberschreitung
wird kein zweiter Dienst gestartet. Unvollständige Ziele bleiben zur Diagnose erhalten.
Ein Fehler beim Paperless-Wiederanlauf wird als Fehler gemeldet, auch wenn schon ein
vollständiges Manifest vorhanden ist. Ein erfolgreicher Container-Start ersetzt keine
fachliche Funktionsprüfung des Dienstes.

### Umfang

- LDI: sämtliche Anwendungstabellen, Originale, Artefakte, Quarantäne und Spool.
- Paperless: PostgreSQL-Dump sowie Volumes `data`, `media`, `consume`, `export`.
- Aktive LDI-Einstellungen inklusive Tokens, vollständige Taxonomie und Compose-Secrets.
- Manuell gewähltes Standardmodell und unverarbeitete Inbox.

Modellgewichte, rekonstruierbarer Embedding-Cache, Browser-Sitzungen und Protokolle
werden nicht gesichert. Der Quellcode/Versionsstand muss separat erhalten bleiben.
Die aktuelle Umsetzung unterstützt den bestehenden lokalen Compose-Stack; frei
verteilte Datenbanken oder beliebige fremde Paperless-Installationen noch nicht.
Während der Sicherung dürfen externe Programme Inbox und Konfiguration nicht ändern.

## Prüfen ohne produktive Daten zu überschreiben

**Dateien prüfen** vergleicht Dateiumfang und SHA-256-Prüfsummen; zusätzliche Dateien,
fehlende Dateien, veränderte Inhalte und symbolische Verknüpfungen werden abgewiesen.
Ein vollständiges Stack-Backup besitzt `complete.json`. Die darin enthaltenen
Prüfsummen schützen gegen unbeabsichtigte Beschädigung, nicht gegen einen Angreifer,
der auch das Manifest ändern kann.

**LDI-Wiederherstellung testen** prüft zunächst das vollständige Manifest und stellt
LDI danach in einer neuen temporären SQLite-Datenbank und Datenablage wieder her.
Diese werden anschließend entfernt. Der Test prüft Importierbarkeit, Tabellen und
Dateien. Er ersetzt ausdrücklich **keinen PostgreSQL-/Paperless-Restoretest**.
Die Oberfläche bietet keine Wiederherstellung über der laufenden Installation an.

## Kommandozeile

Native LDI-Dienste vorher geordnet beenden, bestehende Secrets-Umgebung setzen:

```sh
.venv/bin/python scripts/stack_backup.py \
  --destination /EXTERNAL/backup-neu \
  --native-services-stopped
```

Nur LDI sichern:

```sh
.venv/bin/ldi backup /EXTERNAL/backup-neu/ldi
```

Nur in eine neue, leere, migrierte Datenbank und leere Datenwurzel zurückspielen:

```sh
export LDI_CONFIG=/EXTERNAL/restore-server.yaml
.venv/bin/ldi db upgrade
.venv/bin/ldi restore /EXTERNAL/backup-neu/ldi
.venv/bin/ldi reconcile
```

Quell- und Zielschema müssen übereinstimmen. Vorher Manifest prüfen; nur eigene
vertrauenswürdige Sicherungen verwenden. Ein fehlgeschlagener Restore kann Dateien
im neuen Ziel hinterlassen. Kein automatisches Löschen oder Überschreiben.

## Vollständige isolierte Wiederherstellungsprobe – noch offen

1. Neues Compose-Projekt, separate Ports, neue Volumes und neue Konfiguration anlegen.
2. Passende gesicherte Paperless-Version sowie die Datenbank starten; Paperless
   für den Import gestoppt lassen.
3. `paperless.dump` in die leere Ziel-Datenbank importieren, Rollenrechte prüfen.
4. Volumenarchiv ausschließlich in die neuen passenden Zielvolumes einspielen.
5. LDI-Snapshot importieren, private Taxonomie und Einstellungen auf neue Pfade
   anpassen. Browser-Anmeldung neu einrichten; Sitzungen werden nicht übertragen.
6. Dokumente und Metadaten im Ziel prüfen. Paperless-Verknüpfungen bei geändertem
   Ziel erst nach Originalhash-Abgleich migrieren; keine blinden Neu-Uploads.

Automatisierte Tests verwenden synthetische Dokumente. Docker-Kommandos werden in
Transporttests simuliert. Eine vollständige Live-Sicherung und Paperless-
Wiederherstellung sind damit nicht nachgewiesen und wurden noch nicht ausgeführt.
