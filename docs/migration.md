# Migration auf andere Hosts

Datenbankmigration: `.venv/bin/ldi db upgrade`; aktueller Stand 0002. 0001 enthält
ein unveränderliches Schemasnapshot, 0002 einen PostgreSQL-spezifischen GIN-Index.
Vor jeder zukünftigen Migration konsistentes Backup; destruktive Downgrades werden
nicht angeboten. Upgrade aus 0001 und wiederholtes Upgrade sind getestet.

Hostwechsel ist mehr als ein URL-Wechsel:

1. Native Schreiber und Paperless konsistent stoppen, beide Datenbestände sichern.
2. Neue getrennte Datenbanken/Rollen und Dateiwurzeln einrichten, isoliert restaurieren.
3. Pfade/Secrets/Taxonomie in externer Konfiguration setzen; Dienste auf TLS mit expliziter
   HTTP-Origin-Allowlist umstellen. PostgreSQL remote nur mit verifizierter TLS-CA.
4. Archivlinks sind an die Paperless-Zielbasis gebunden. Neue Zielbasis muss vorhandene
   Original-IDs durch tatsächlichen Download/Hash erneut zuordnen. Niemals per einfacher
   SQL-URL-Ersetzung alte IDs als bereits verifiziert deklarieren.
5. Rechte und aktive Generationen vor Nutzungsfreigabe prüfen; alte Token widerrufen.
6. Fulltextindex auf PostgreSQL neu aufbauen/prüfen. Vektorindex wäre wiederaufbaubar,
   ist aber in dieser Version nicht aktiviert.

OcrMac ist macOS-spezifisch. Der native Mac-Worker kann mit expliziten Endpoints weiter
arbeiten; auf Linux muss ein separat geprüfter OCR-Adapter implementiert werden. Es gibt
keinen stillen Wechsel auf Tesseract, Cloud-OCR oder Ollama.

Keine absoluten Hostpfade im öffentlichen Dokumentvertrag: Dokumente/Originale/Quellen
werden über IDs abgerufen. Betriebspfade stehen nur in externer Konfiguration und lokalen
Diagnose-/Reconciler-Befehlen.
