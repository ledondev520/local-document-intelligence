# Lokales OCR-Labor

Start im Repository: `.venv/bin/ldi ocr-ui`, dann http://127.0.0.1:8091 öffnen.
Die Seite ist eine eigene kleine LDI-Testoberfläche, nicht die offizielle Docling-Serve-GUI.
Die mit Docling 2.31 kompatible Serve-0.7-Oberfläche stellt OcrMac nicht zur Auswahl;
das Labor nutzt deshalb direkt denselben DoclingAdapter wie der LDI-Worker.
Keine zusätzlichen Python-Pakete, Modell-Downloads oder Änderungen an Paperless.

PDF wählen und „Beide Verfahren vergleichen“ starten. Standard nutzt vorhandenen
PDF-Text plus bedarfsweise OCR; Ganzseiten-OCR erzwingt neue Erkennung. Beide verwenden
Apple Vision accurate und die in server.yaml konfigurierten Sprachen (aktuell de-DE/en-US).
Docling 2.31 rendert für OcrMac mit 216 dpi. Die Verfahren laufen nacheinander und
teilen den OCR-Dateilock mit dem Worker. Eine Wartezeit bei laufendem Worker ist normal.
Originalvorschau bleibt lokal im Browser; Text und Seitenbelege erscheinen getrennt.

Die Testseite verändert weder Produktionskonfiguration noch LDI-Dokumente. Ein gutes
Testergebnis muss anschließend bewusst durch Reprocessing in den produktiven Datenstand
übernommen werden. Keine Klassifikation, automatische Korrektur oder Freigabe im Labor.

Nur Loopback, Hostprüfung und zufälliger Sitzungstoken für Uploads; keine externen
Webressourcen, keine URL-Imports. Uploadgrößen-/Seitenlimits aus der Konfiguration,
PDF-Prüfung im Unterprozess, temporäre Dateien werden nach dem Request gelöscht.
Ergebnisse bleiben im geöffneten Browser sichtbar, bis die Seite neu geladen wird.
Ein harter Prozessabbruch kann temporäre Dateien hinterlassen; kein Persistenzversprechen
über SIGKILL/Stromausfall. Kein Hintergrund-Autostart eingerichtet.

Verifiziert am 11.10.2026: synthetischer Scan, beide echten OCR-Durchgänge erfolgreich
(8,86 s / 5,55 s). Siehe `probes/ocr-ui.json`. Uploadschutz, Hostprüfung, Größenlimit,
beschädigtes PDF und Modusvergleich zusätzlich automatisiert getestet.

## Granite-Docling im Labor

Zusätzlich gibt es „Granite-Docling (experimentell)“ und den Vergleich
„Ganzseiten-OCR / Granite“. Die Verfahren laufen nacheinander, teilen den
OCR-Lock und ändern weder Dokumente noch die produktive Erkennung.
Granite verarbeitet gerenderte Seiten mit `ibm-granite/granite-docling-258M`.
Die Ausgabe wird über Docling-Core von DocTags nach Markdown konvertiert.
Seitenbelege im Labor sind ganze Seiten, keine präzisen Wortkoordinaten.

Der separate Transformers-Adapter hält die bestehende Docling-Pipeline und
Lockdatei unverändert. Er nutzt Apple MPS, falls verfügbar, sonst CPU.
Das Zeitlimit gilt je Verfahren; auf 8192 Ausgabetokens begrenzte oder leere
Seiten brechen den Lauf ab, statt ein scheinbar vollständiges Ergebnis zu liefern.

Vor Verwendung muss ein vollständiger lokaler Transformers-Modellordner
bereitgestellt werden (kein GGUF). Konfigurationsschlüssel in der privaten
Server-Konfiguration: `granite_artifacts: /absoluter/pfad/zum/modell`.
Ohne expliziten Pfad wird `<data_root>/models/granite-docling-258M` verwendet.
Benötigt werden mindestens config.json, preprocessor_config.json,
tokenizer_config.json, tokenizer.json und model.safetensors sowie die übrigen
zum offiziellen Snapshot gehörenden Processor-Dateien.

Die Oberfläche zeigt fehlende Dateien und sperrt die Granite-Verfahren.
Eine positive Dateiprüfung bestätigt noch nicht die Inferenzfähigkeit.
Laden erfolgt ausschließlich lokal, ohne Remote-Code und ohne automatische
Downloads. Das Modell muss separat und ausdrücklich bereitgestellt werden.

Referenz: https://huggingface.co/ibm-granite/granite-docling-258M
Abnahme: synthetische UI-/Adaptertests separat von echter Modellinferenz.
Solange die Gewichte fehlen, ist kein Qualitätsvergleich mit Granite erfolgt.

### Lokaler Granite-Test vom 15.10.2026

Offizieller Snapshot `982fe3b40f2fa73c365bdb1bcacf6c81b7184bfe` von
`ibm-granite/granite-docling-258M` wurde nach ausdrücklicher Downloadfreigabe
im privaten Modellordner installiert. Echte Offline-Inferenz auf einer
synthetischen einseitigen Rechnung: 71,79 Sekunden. Netto 100,00 EUR,
Steuer 19,00 EUR und Gesamt 119,00 EUR wurden erkannt. Rechnungsnummer und
Datum fehlten; der Gesamtbetrag wurde doppelt ausgegeben. Dies bestätigt die
technische Ausführbarkeit, aber keine Qualitätsverbesserung gegenüber Apple Vision.
Granite bleibt experimentell und ausschließlich im Labor auswählbar.

### Zeitlimit im Labor

Im Labor gilt standardmäßig ein Zeitlimit von 30 Minuten je Verfahren. Die Auswahl
bietet 10, 30, 60 oder 120 Minuten. Bei einem Vergleich laufen zwei Verfahren
nacheinander; die Gesamtdauer kann entsprechend doppelt so lang sein. Das Limit
schließt das Warten auf den gemeinsamen OCR-Lock ein. Die produktive Worker-
Konfiguration bleibt unverändert. Das CPU-Limit berücksichtigt die Anzahl der
CPU-Kerne; die äußere Prozessgrenze begrenzt weiterhin die verstrichene Zeit.

### Granite-KV-Cache (18.10.2026)

Die lokal installierte Modellkonfiguration enthält `text_config.use_cache=false`.
Der Laboradapter setzt deshalb für jeden Aufruf Text-/Generierungskonfiguration
und `generate(use_cache=True)` ausdrücklich auf Cache-Nutzung. Die Modelldateien
werden nicht verändert. MPS, Float32 und SDPA bleiben erhalten; neue Gewichte oder
alternative Server sind dafür nicht nötig. Auf diesem Mac ist MPS außerhalb der
Codex-Sandbox verfügbar; eine Sandbox-Abfrage allein ist kein verlässlicher
Nachweis fehlender GPU-Unterstützung.

Der Adapter läuft pro Versuch in einem neuen Prozess, daher greift die Änderung
beim nächsten Granite-Laborlauf ohne Neustart des OCR-Webservers. Bereits laufende
Versuche verwenden ihren alten Code. Die gemeinsame OCR-Sperre serialisiert
Versuche; Wartezeit auf einen anderen Versuch zählt zum äußeren Zeitlimit.

Lokale Messung auf derselben synthetischen Einzelseite mit MPS: ohne Cache
67,36 Sekunden, mit Cache 8,82 Sekunden (einschließlich Laden/Start, rund 7,6-fach
schneller). Der ausgegebene Markdown-Text war identisch. Der Lauf mit Cache umfasst
zusätzlich den Adapter-Subprozess. Das ist ein Geschwindigkeitstest, keine Abnahme
realer mehrseitiger Dokumente: Rechnungsnummer/Datum wurden auf der Testseite nicht
vollständig erkannt, der Gesamtbetrag erschien doppelt. Die vorherige Messung mit
Wartezeit auf den alten Laborlauf wurde nicht als Inferenzvergleich verwendet.
