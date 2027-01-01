# Produktive OCR-Gegenprüfung

## Lokale Pipeline

Die private `server.yaml` kann folgende Einstellungen verwenden:

```yaml
extraction_mode: apple_paddle
paddle_backend: mlx
paddle_image_ocr: false
```

`apple_paddle` verwendet Apple Vision direkt als Hauptquelle. Danach läuft
PaddleOCR-VL unabhängig. Auf dem Mac nutzt `mlx` die bereits eingerichtete
separate MLX-Umgebung; `cpu` verwendet den vorhandenen CPU-Adapter. Es werden
keine Modelle heruntergeladen. Die Einstellung `docling` erhält die bisherige
Einzelpipeline und bleibt der portable Konfigurationsstandard.

In der Doppelpipeline bleibt die generative Bildblock-OCR von Paddle immer aus:
Sie kann Barcodes als erfundenen Text interpretieren. Apple liest die Seite
unabhängig und bleibt auch bei Paddle-Fehlern erhalten. Das Abschalten kann
zugleich echte Bild-/Logotexte in der Paddle-Spur entfernen. Außerhalb dieser
Pipeline steuert `paddle_image_ocr` den Laboradapter.

Die Quellen werden mit getrennten Beleg-IDs, Engine, Seite und verfügbaren
Positionen gespeichert. HTML-Tabellen und Markdown sind passiv darstellbar;
Skripte, externe Bilder und Links aus OCR-Inhalten werden nicht ausgeführt.

## Vergleich und Dokumentprüfung

- Der Zahlenvergleich meldet Fundstellen, die auf derselben Seite nur eine
  Engine gelesen hat. Er toleriert deutsche Tausender-/Dezimaldarstellung.
  Er ist kein räumlicher Zellabgleich und kein Nachweis vollständiger Erkennung.
- Die Inhaltsanalyse läuft getrennt für Apple und Paddle. Apple liefert den
  Hauptvorschlag. Paddle-Vorschläge stehen daneben und können ausdrücklich
  samt Belegen übernommen werden. Widersprüchliche strukturierte Felder
  verlangen eine bewusste Prüfung. Unterschiedliche Titel/Zusammenfassungen
  bleiben ebenfalls sichtbar, gelten aber nicht allein als sachlicher Fehler.
- Zwei identische Vorschläge sind keine automatische Freigabe.
- Bei Abbruch einer Paddle-Auswertung erscheint die Gegenprüfung als unvollständig.
  Die Apple-Ausgabe und die weiterhin erforderliche menschliche Freigabe bleiben.
- Bereits gespeicherte Reviewwerte haben im Formular Vorrang. Neue Vorschläge
  überschreiben sie nicht. Eine erneute vollständige Verarbeitung setzt den
  Reviewstatus wie bisher auf „Zu prüfen“, erhält aber Werte und alte Belege.

Die zwei Inhaltsanalysen benötigen zusätzlich Zeit beim lokalen Sprachmodell.
OCR-Laufzeiten allein sind deshalb keine Gesamtzeit der Pipeline.

## Manuelle Docling-Nachprüfung

„Mit Docling nachprüfen“ in der Dokumentprüfung legt einen persistenten Auftrag
`ocr:docling` für die aktive Dokumentgeneration an. Die aktuelle Umsetzung
verarbeitet das **gesamte Dokument**, nicht nur einen ausgewählten Ausschnitt.
Docling nutzt Ganzseiten-OCR und seine Layout-/Tabellenanalyse; Granite ist
hier nicht beteiligt. Nach Abschluss über „Aktualisieren“ die zusätzlichen
Belege laden. Im OCR-Tab „Docling-Nachprüfung“ wählen; auch die Markdown-Vorschau
kann diese Quelle anzeigen. Eine zusätzliche Inhaltsanalyse liefert separat auswählbare Docling-Feldvorschläge
mit eigenen Belegen. Auch bei deren Ausfall bleiben die OCR-Belege verfügbar.
Docling ersetzt weder den Hauptvorschlag noch manuelle Felder und löst
keine automatische Paperless-Übertragung aus.

Pro Generation gibt es einen idempotenten Docling-Auftrag. Erneutes Klicken
legt keine parallelen Kopien an; fehlgeschlagene Aufträge können ausdrücklich
neu angestoßen werden. Erfolgreiche Ergebnisse werden wiederverwendet. Bei einer
neuen Dokumentgeneration wird ein alter laufender Auftrag vor dem Speichern
abgewiesen. Lese-/Hermes-Konten können keine Nachprüfung starten.

## Installation auf einem externen Host

Das Docker-/Portainer-Paket mit authentifizierter Weboberfläche und persistenten
Daten ist vorbereitet (siehe `docker-installation.md` und
`portainer-traefik-apple-ocr.md`). Die neue Doppelpipeline ist zunächst lokal
zu erproben; damit ist noch keine Abnahme in der Zielumgebung erfolgt.

Apple benötigt macOS. Die bestehende HTTPS-/Token-Anbindung `apple_ocr_url`
unterstützt jetzt getrennte Aufträge für Apple direkt (`direct`) und Docling
(`docling`). Beide Seiten müssen diesen Softwarestand verwenden. Vorhandene
Docling-Auftragsschlüssel bleiben erhalten. Die persistente Outbox gleicht
unklare Uploadausgänge weiterhin per GET ab; kein blinder Wiederholungsupload.
Die Adresse des Mac-Dienstes bleibt frei konfigurierbar, einschließlich eigener CA.

MLX läuft nicht im Linux-Container. Für `apple_paddle` auf Linux braucht der
Worker eine separat installierte Paddle-CPU-Laufzeit und lokale Modelle.
Das bisherige Docker-Image installiert diese nicht automatisch; eine GPU-/Remote-
Paddle-Anbindung und deren Abnahme in der Zielumgebung sind gesonderte nächste Schritte.
Der externe Sprachmodellserver bleibt unabhängig davon konfigurierbar.

## Testnachweise

Synthetische automatisierte Tests prüfen Quellenisolation, Ausfall der
Gegenprüfung, getrennte Feldvorschläge/Belege, Berechtigungen, idempotente
Docling-Aufträge, verworfene veraltete Ergebnisse und Erhalt manueller Werte.
Live-Prüfungen mit echten lokalen Engines werden getrennt dokumentiert.
Private Dokumente, Modellgewichte, Tokens und Live-Ergebnisse gehören nicht ins Repo.
