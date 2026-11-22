# Taxonomie und Extraktion v2

Stand: 12. Oktober 2026. Erste technische Ausbaustufe der Konzeptgrundlage.

## Implementiert

Die Registry akzeptiert weiterhin die bisherige einzelne YAML-Datei oder ein
Verzeichnis mit `domains.yaml`, `classification_domains.yaml`, `types.yaml`,
`organisations.yaml`, `projects.yaml`, `properties.yaml`, `correspondents.yaml`,
`subjects.yaml` und `tags.yaml`. Einträge enthalten `label`, optional
`labels: {de: ..., en: ...}`, `aliases` und bestehende `synonyms`.
Mehrdeutige Aliasse führen zu einem Konfigurationsfehler, nicht zu einer geratenen
Zuordnung. Exakte bestehende IDs bleiben gültig, auch bei `contract`/`CONTRACT`.

`config/taxonomy/` enthält einen allgemeinen Startkatalog ohne persönliche
Stammdaten. Persönliche Kataloge gehören außerhalb des Repositorys.
Organisationen, Projekte, Immobilien und Korrespondenten sind zunächst leer;
unbekannte Bezeichnungen werden als prüfbare Kandidaten gespeichert. Absender
und Empfänger können unabhängig davon als belegter Dokumenttext erkannt werden.

`Document.domain` bleibt ausschließlich der bisherige Sicherheitsbereich.
`Proposal.classification_domain` enthält die neue fachliche Einordnung. Eine
KI-Zuordnung ändert weder Berechtigungen noch den Sicherheitsbereich.

Der Pydantic-Vorschlag wurde additiv erweitert. Vorhandene JSON-Felder und
Review-Historien bleiben unverändert lesbar; keine SQL-Datenmigration ist nötig.
Die fachlichen Daten bleiben vorerst im versionierten Vorschlag/Review-JSON.
Eigenständige Entitäts-, Beziehungs- und Faktentabellen folgen später.

## Auswertung

1. Allgemeine Metadaten und Klassifikation.
2. Zahlen und explizite Datumsangaben unabhängig vom Dokumenttyp prüfen; bei
   Vertragstypen zusätzlich die Vertragsfelder. Jede Stufe hat ein auf ihre
   erlaubten Felder beschränktes Pydantic-Antwortschema.
3. Zusammenführung belegter Angaben und Prüfung der einzelnen Werte, dann
   feldübergreifende Betragsprüfung. Widersprüche und ungültige Werte werden
   ausdrücklich für das Review markiert; gültige andere Angaben bleiben erhalten.

Allgemein: Titel, Zusammenfassung, Sprache, Datum, Beteiligte, eigene Organisation,
fachliche Domain, Projekt/Immobilie, Sachgebiete und kontrollierte Tags.
Rechnung: Nummer, Kunden-/Bestellnummer, Lieferdatum, Zahlungsziel, Netto, Steuer,
Brutto und Währung. Vertrag: Referenz, Parteien, Beginn, Ende, Kündigungsfrist,
Verlängerungsregel und Zahlungsintervall. Das sind Grundschemata, noch keine
vollständige Positions-, Steuergruppen- oder Klauselanalyse des Zielkonzepts.

Ohne bekannte eigene Organisation wird die Rechnungsrichtung nicht als sicher
behandelt. Das Review zeigt gegebenenfalls einen entsprechenden Hinweis.

Die Aufteilung misst den serialisierten Request einschließlich Katalog,
Systemtext, Schema und Antwortreserve konservativ in Bytes. Quellen werden ohne
Textverlust aufgeteilt. Geldwerte verschiedener Abschnitte werden erst nach dem
Zusammenführen gemeinsam geprüft. Für Organisationen, Projekte, Immobilien und Korrespondenten werden nur explizite
Namens-/Alias-Treffer des Dokumenttexts als Kandidaten übergeben. Die Detailauswertung
benötigt keine Stammdatenkataloge. Sehr große Typ-/Sachgebietskataloge oder sehr
viele passende Entitäten können weiterhin das Budget überschreiten.

Neue Felder und Kandidaten/Validierungshinweise sind in der Review-Oberfläche
sichtbar. Ein Vorschlag mit Validierungshinweisen kann nicht ungeprüft per
`accept` übernommen werden; eine geprüfte Korrektur durchläuft die vollständige
Validierung. Manuell gespeicherte Werte bleiben bei Reindex erhalten.

## Bestehende Installation umstellen

Zunächst laufende LDI-Jobs regulär abschließen lassen und die LDI-Dienste selbst
beenden. llama.cpp und Hermes bleiben unberührt. Ein neues Zielverzeichnis wählen:

```sh
.venv/bin/python scripts/migrate_taxonomy.py \
  --destination "$HOME/.config/ldi/taxonomy-v2"
```

Das Werkzeug übernimmt die vorhandenen Kataloge, ergänzt die allgemeinen neuen
Kataloge und bewahrt eine Kopie der alten Daten als `legacy-source.yaml` auf.
Es überschreibt kein vorhandenes Ziel und ändert keine Serverkonfiguration.
Der alte Vertrags-Alias wird auf den neuen Typ aufgelöst; die alte exakte ID
bleibt lesbar. Bei anderen Alias-Konflikten bricht der Export ab.

Anschließend in der privaten `server.yaml` den absoluten `taxonomy`-Pfad auf das
neue Verzeichnis setzen. API, Worker, Scanner und Review mit derselben
Konfiguration neu starten. Bereits gestartete Python-Prozesse laden Code und
Kataloge nicht automatisch neu. Vorhandene Testdokumente danach per `ldi reindex
DOCUMENT_UUID` neu verarbeiten. Der neue Fingerabdruck berücksichtigt alle
Kataloge sowie Prompt-/Schemaversion; alte ausstehende Jobs werden daher nicht
stillschweigend unter neuen Regeln weitergerechnet.

Die automatische Übertragung nach Paperless bleibt bei dem freigegebenen Titel.
Das Laden privater Stammdaten aus dem Konzept, die produktive Umstellung und
Neuprüfung der sieben Dokumente sind gesonderte Betriebsschritte.
