# OCR-Profile in der Administration

Unter „OCR-Pipeline“ zeigt LDI versionierte Profile. Die Auswahl wirkt auf neue
Dokumente und bewusst angestoßene Neuerkennungen. Sie verändert keine bestehenden
Dokumentwerte, Belege oder Freigaben. Der gespeicherte Standard liegt privat in
`data_root/ocr-default.json` und gehört ins Backup.

Vor dem Wechsel die Warteschlange vollständig abarbeiten lassen, anschließend
pausieren. Nur ein Operator kann ein verfügbares Profil speichern. Danach die
Verarbeitung fortsetzen. Ein Worker-Neustart ist für weitere Aufträge nicht nötig.

Profile:
- Apple Vision direkt (nativ oder konfigurierter Mac-Dienst)
- Docling + Apple Vision, Ganzseiten-OCR
- Docling + Tesseract, Ganzseiten-OCR
- Apple Vision + Paddle-Gegenprüfung (CPU oder MLX; experimentell)
- PaddleOCR-VL allein (CPU oder MLX; experimentell)

Die Verfügbarkeitsprüfung kontrolliert installierte Laufzeiten und lokale
Modellvoraussetzungen. Ein konfigurierter Mac-Dienst wird dabei nicht kontaktiert.
Erreichbarkeit und OCR-Qualität müssen im Labor geprüft werden. Fehlende Modelle
werden niemals automatisch geladen. Im Basis-Dockerimage sind Paddle/MLX nicht
enthalten; MLX benötigt macOS.

Die feste Profilregistrierung in `src/ldi/ocr_profiles.py` wird mit Anwendungscode
ausgeliefert. Weitere Pipelines erhalten eigene IDs, Verfügbarkeitsprüfung,
Adaptertests und einen Eintrag im Verarbeitungsfingerprint. Keine Installation
beliebigen Plugin-Codes über die Weboberfläche. Ein Update ändert den gespeicherten
Standard nicht automatisch; unbekannte entfernte Profile führen zu einem Fehler
statt zu einem stillen Ersatzverfahren.

Die Pipeline prüft weiterhin aktive Generation und Quellenherkunft. Ein
Konfigurationswechsel bei einem konkurrierend angelegten Auftrag erzeugt
Prüfbedarf statt einer Verarbeitung unter einem unpassenden Fingerprint.
