# Architektur und Entscheidungen

LDI ist ein natives Python-Paket. HTTP-/OCR-Adapter sind austauschbar; Tests verwenden
injizierte Fakes. `intake.py` übernimmt Originalbytes; `jobs.py` verwaltet transaktionale
Leases; `pipeline.py` orchestriert Stufen; `service.py` erzwingt fachliche Rechte und
Review; `api.py` und `cli.py` sind dünne Zugänge.

## ADR 1: PostgreSQL produktiv, SQLite nur Testadapter

Eigene Rolle/Datenbank `ldi`, getrennt von `paperless`. SQLAlchemy-Tabellen enthalten
Dokumente, Vorkommen, Runs, Jobs, Artefakte, Belege, Reviews, Outbox, Archivlinks,
Audit und Betriebssteuerung. Fachfelder liegen als validiertes JSON im Dokument,
nicht in einer zusätzlichen EAV-Tabelle. Decimal wird verlustfrei als Zeichenfolge
serialisiert. Revisionen speichern Vorher/Nachher separat.

Alembic 0001 verwendet ein eingefrorenes Schemasnapshot; 0002 ergänzt den PostgreSQL-
GIN-Volltextindex. SQLite-Suche ist eine eingeschränkte Testsimulation (escaped LIKE),
kein Ersatz für die noch ausstehende PostgreSQL-Live-Abnahme.

## ADR 2: At-least-once Jobs, Fencing, keine Exactly-once-Behauptung

Claims geschehen per Transaktion, PostgreSQL `FOR UPDATE SKIP LOCKED` und zusätzlicher
CAS-Bedingung. Heartbeats verlängern Leases. Jeder Abschluss prüft Besitzer, Token,
Zeit, Aktivität und Generation. OCR/HTTP laufen außerhalb von Transaktionen.
Stufenabschluss und Folgejobs sind atomar. Exponentieller Retry mit Jitter ist begrenzt;
Review/Fehler bleiben sichtbar. Ein alter Worker kann keine neue Generation committen.

Dateien: Kopie, Hash über gesicherte Bytes, fsync, atomarer Rename. Originale werden
nicht gelöscht. Quelle wird vor/nach Kopie verglichen; unzulässige Symlinks abgelehnt.
Dateisystem/DB haben keine gemeinsame Transaktion: der Reconciler meldet Orphans,
fehlende Originale und Artefakt-Hashfehler. Er löscht nichts. Erneuter Inbox-Abgleich
übernimmt eine vor dem DB-Commit abgelegte Originalkopie sicher wieder.

## ADR 3: Paperless-Outbox

Eine Uploadoperation pro Dokument und Ziel. Noch **vor** dem POST wird
`outcome_unknown` committed. Antwort-Task-ID wird gesondert sofort gespeichert.
Polling und Archivlink sind getrennt. SUCCESS reicht nur zusammen mit Dokument-ID
und SHA256 des Originaldownloads. Missing/Failure/Duplicate-Tasks werden über echte
Originalbytes aufgelöst. Ein ausstehender Task wird begrenzt weiter gepollt.

Ohne live-verifizierten Custom-Field-Suchfilter nutzt der Reconciler einen begrenzten,
vollständigen API-Scan (maximal 10.000 Dokumente). Kein Treffer, mehrere identische
Treffer oder überschrittenes Scanbudget führen zu Review. Dieser sichere Fallback
kann bei großen Archiven teuer sein. Ein ausstehender Scan ist kein Grund zum Re-POST.

## ADR 4: Eigentum an Metadaten

| Feld | Eigentümer / Verhalten |
|---|---|
| Original/Archivderivate | Paperless |
| Titel | LDI darf **nur freigegebenen** Titel schreiben; Snapshotvergleich vor PATCH |
| Tags, Korrespondent, Typ, Paperless-Datum | Mensch/Paperless; werden von LDI nie überschrieben |
| Fachfelder, Vorschlag, Belege, Reviewhistorie | LDI |
| LDI-Korrelation | optionales dediziertes Text-Custom-Field bei Upload |

Jede Titelrevision besitzt eine eigene Outbox. PATCH schreibt nur den Titel, keine
vollständige Metadatenliste. Nach verlorenem PATCH-Ergebnis prüft GET den Sollzustand.
Eine erkannte manuelle Titeländerung blockiert weitere Writes. Paperless bietet hier
keinen getesteten atomaren CAS-Vertrag: eine gleichzeitige manuelle Änderung zwischen
GET und PATCH bleibt eine bekannte Integrationsgrenze. Für LDI-Titel keinen konkurrierenden
Paperless-Workflow konfigurieren; bei paralleler Bearbeitung Titel-Sync aussetzen.
Die manuell kontrollierten anderen Felder bleiben auch bei Retry erhalten.

## ADR 5: Review und Rechte

Berechtigungsdomäne kommt aus Intake-/Operator-Konfiguration, nie aus Modelltext.
Byte-Deduplizierung vererbt keine Domänenrechte. Alle Modellwerte sind Vorschläge;
keine automatische Freigabe, auch nicht aufgrund von Konfidenz. Optimistische
Revisionen verhindern konkurrierende Review-Writes. Reprocessing erhält manuelle
Werte und historische Belege, setzt die neue Generation aber wieder auf Review.

## ADR 6: Native OCR und Provenienz

Docling 2.31.0 mit `OcrMacOptions`, de-DE/en-US, ein OCR-Prozess unter Dateilock.
Unterprozess mit Timeout, PDF-Größen-/Seitenlimit. Layout/TableFormer benötigen
explizit eingerichtete lokale Modelle; keine Gewichtsdownloads im Startpfad.
Provenienz trägt Hash, Generation, 1-basierte Seite, Elementreferenz, Text, vorhandene
Bounding Box einschließlich Koordinatenursprung und Tabellenstruktur.

Falls eine mehrseitige Tabelle keine eindeutige Zell-Seitenzuordnung liefert, wird
nicht der gesamte Tabelleninhalt auf jeder Seite als Beleg ausgegeben. Der Rohinhalt
bleibt im Docling-Artefakt, die Quellenstelle weist auf nötige manuelle Zuordnung hin.
Das ist eine bewusste Begrenzung, keine behauptete perfekte Tabellenextraktion.

## ADR 7: Retrieval und optionale Vektoren

Pflichtpfad: PostgreSQL-Volltext mit festen Querybuildern, Domänen-/Typ-/Datumsfilter,
Pagination, aktiver Generation und standardmäßig freigegebenen Inhalten. Ask prüft
Zitier-IDs und Rechte/Generation nach dem Modellaufruf erneut. Unzureichende Quellen
liefern Nichtwissen. Summen verwenden Decimal über alle berechtigten freigegebenen
Werte einer Währung; ausgeschlossene Dokumente werden gezählt.

Embedding-Endpunkt/Token sind separat konfigurierbar. Vektorretrieval ist in dieser
Version bewusst nicht implementiert/aktiviert; das Qdrant-Profil ist Infrastruktur-
Vorbereitung. Es gibt deshalb keine ungetestete Behauptung zu Vektorraumwechseln.
Kein Kernpfad hängt von Qdrant oder Embeddings ab.
