# Entwicklungsplan und Veröffentlichungsweg

Zielstand v0.1.0-alpha.2. Siehe [Release-Ablauf](release-vorbereitung.md).

## Arbeitsstände

Das lokale Entwicklungsrepo ist die Quelle für Änderungen. Es enthält auch
private Betriebshistorie und bekommt keinen Veröffentlichungs-Remote.
Der bereinigte Checkout `dist/ldi-github-public` enthält ausschließlich die
öffentliche Historie und ist mit dem GitHub-Repository verbunden.
`dist` ist kein Backup: die öffentliche Historie liegt zusätzlich auf GitHub.
Betriebsdaten und Secrets werden separat gesichert.

Änderungen werden zuerst lokal implementiert und mit synthetischen Daten geprüft.
Bestehende uncommittete Änderungen dürfen dabei nicht unbesehen mitcommittet werden.
Für jede Veröffentlichung:

1. Einen neuen Export nach `docs/release-vorbereitung.md` erzeugen und prüfen.
2. Öffentlichen Checkout auf unveränderten Arbeitsbaum und aktuellen Remote-Stand
   prüfen. Zwischenzeitliche GitHub-Änderungen bewusst lokal übernehmen; niemals
   durch einen Export unbemerkt überschreiben.
3. Export gegen den öffentlichen Checkout vergleichen, einschließlich Löschungen.
   Nur geprüfte Exportdateien samt Manifest übernehmen, `.git` erhalten.
4. Diff, Lizenzhinweise, Geheimnisprüfung und Tests am Export kontrollieren.
5. Veröffentlichung in der persistenten Outbox vorbereiten, öffentlichen Commit
   pushen und CI prüfen. Bei unklarem Ergebnis zuerst Remote-Zustand abgleichen.
6. Einen neuen Versions-Tag erstellen, beide Image-Builds und Container-Smokes
   abwarten, anonymen Registry-Abruf prüfen und Release dokumentieren.
7. In Portainer bewusst Tag und Image gemeinsam aktualisieren, vorher sichern.

Kein automatischer Push aus der lokalen Betriebsinstallation. Veröffentlichungen
bleiben ein eigener, ausdrücklich beauftragter Schritt. Die öffentliche Alpha
wird durch lokale Entwicklungsänderungen nicht verändert.

## Modulare Dateiformate

- [x] Zentraler Formatkatalog unabhängig von OCR-Profilen, Inbox-Routing darüber.
- [ ] Originalformat, MIME-Typ und Originaldatei dauerhaft speichern; abgeleitete
  Ansichten separat mit Herkunft und Hash führen. Bestehende PDFs migrieren.
- [ ] Bilder: begrenzte Dekodierung, mehrseitige TIFFs, PDF-Prüfansicht, vorhandene
  OCR-Pipeline und unverändertes Original. Synthetische Ende-zu-Ende-Tests.
- [ ] DOCX und ODT: strukturierte Docling-Extraktion, separate Prüfansicht;
  Absätze/Tabellen als Beleganker auch ohne Seitenkoordinaten unterstützen.
- [ ] Pages: optionale iWork-Abhängigkeiten separat prüfen, synthetische Dateien
  testen; originalgetreue Vorschau und portabler Betrieb gesondert klären.
- [ ] Paperless: pro Format festlegen, ob Original oder abgeleitetes Archiv-PDF
  übertragen wird. Keine zweite unbeabsichtigte Archivierung; persistente Outbox.
- [ ] GUI und API zeigen verfügbare Formate und fehlende Voraussetzungen an.
- [ ] Später XLSX/ODS/CSV, PPTX/ODP und EML/MSG mit passenden Belegankern ergänzen.

Ein Katalogeintrag bedeutet noch keine Freigabe. Derzeit ist nur PDF aktiviert.
Dateiendungen dienen ausschließlich zur Auswahl des Importwegs; jeder Importweg
braucht eine Inhaltsprüfung, Größen-/Laufzeitgrenzen und sichere Verarbeitung.
Office-Text wird direkt extrahiert; OCR dient eingebetteten Scans und Nachprüfung.
Manuelle Reviewwerte, Rechte und aktive Generation bleiben verbindlich.

## Abnahmekriterien je Format

Original unverändert erhalten; strukturierter Text vollständig zuordenbar;
Prüfansicht ausdrücklich als Original oder Ableitung gekennzeichnet;
Belegauswahl, Suche und Paperless-Übertragung funktionieren; Wiederholung und
Neustart erzeugen keine unerwünschten Duplikate. Erst danach Format aktivieren.
Synthetische Tests und Live-Abnahme mit echten Dokumenten getrennt ausweisen.

Referenz: https://docling-project.github.io/docling/usage/supported_formats/

## Docker Desktop (28. November 2026)

- [x] Separater Desktop-Stack ohne Traefik, mit Loopback-Ports und privaten Bind-Mounts.
- [ ] Native Mac-Dienste über geprüfte Endpunkte anbinden; MLX-Labor remote ergänzen.
- [ ] Backup/Restore und vollständige Funktionsabnahme vor Bestandsübernahme.

Siehe [Desktop-Betrieb](docker-desktop.md). Keine Umschaltung auf einen
funktionsreduzierten Container ohne native Dienstanbindung.

## Gemeinsame OCR-Auswertung und weniger Reviewaufwand

Stand 05.12.2026: Die Felderkennung verwendet die verfügbaren Apple-, Paddle-
und Docling-Quellen gemeinsam, mit Herkunft, Seiten und unveränderten Beleg-IDs.
Docling bleibt eine manuell beauftragte Nachprüfung. Deren Ergebnis wird zusammen
mit den vorhandenen Hauptquellen ausgewertet.

- [x] Gemeinsame Felderkennung und automatische Belegzuordnung.
- [x] Bestehende OCR-Texte ohne neue OCR über „OCR gemeinsam auswerten“ auswerten.
- [x] Entwürfe und freigegebene Werte erhalten; Vorschläge separat erneuern.
- [x] Fehlende Felder und Belege ausdrücklich gesammelt ergänzen; Konflikte,
  ungültige Vorschläge und fremde/veraltete Quellen dabei ausschließen.
- [x] Kompakte Übertragung: Herkunft einmal je Block, jede Textzeile mit eigener ID.
- [ ] Breite Qualitätsabnahme an unterschiedlichen Dokumenttypen und Modellen.

Das konfigurierte Kontextbudget bleibt verbindlich. Größere Dokumente werden
weiterhin in Abschnitten verarbeitet; dies ist keine Garantie für vollständige
Kontextauflösung oder richtige Zuordnungen. Ungeklärte Konflikte bleiben sichtbar.
Modellvergleiche speichern eigene Ergebnisse und ändern weder Reviewwerte noch
Modellstandard. Synthetische Tests und Live-Abnahme werden getrennt dokumentiert.
