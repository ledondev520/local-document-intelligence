# LDI-Design für Paperless 3.3.0

`ldi-theme.css` gestaltet die Oberfläche. Die beiden aus Paperless 3.3.0
übernommenen Django-Vorlagen ergänzen jeweils einen Stylesheet-Link. Navigation,
Formulare und Anwendungscode sind unverändert. Die Vorlagen gehören zum
Paperless-ngx-Projekt (GPL-3.0); Herkunft: Container-Version 3.3.0.

Compose bindet die Theme-Dateien schreibgeschützt ein. Nach CSS-Änderungen kann
wegen WhiteNoise-Dateicache ein Paperless-Neustart erforderlich sein. Bei einem
Paperless-Update zuerst die beiden Vorlagen aus der neuen Version übernehmen und
nur den Link zu `ldi-theme.css` wieder einsetzen. Keine alten Angular-Dateinamen
festschreiben. Helles/dunkles/automatisches Design werden unterstützt.

Rücknahme: die Theme-Mounts aus `infra/compose.yaml` entfernen und ausschließlich
den Paperless-Service neu erstellen. Datenvolumes bleiben erhalten.

Die separate Django-Verwaltung unter `/admin/` erhält `ldi-admin.css` über eine
kleine erbende Vorlage `admin-base-site.html`. Diese ergänzt nur den CSS-Link;
Djangos Originalvorlage, Navigation und Berechtigungsformulare bleiben erhalten.
Der eigene Hell/Dunkel-Schalter der Verwaltung bleibt nutzbar.

## Lizenzhinweise

Die beiden übernommenen Templates einschließlich ihrer Anpassungen bleiben
unter GPLv3. Vollständiger Text: [GPLv3](LICENSE.GPL-3.0).
Quellcommit und Änderungsvermerke: [Fremdmaterial](../../THIRD_PARTY_NOTICES.md).
Eigene CSS-Dateien und die kleine erbende Admin-Vorlage stehen unter MIT.
