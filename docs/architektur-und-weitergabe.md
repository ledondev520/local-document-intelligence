# LDI: Architektur und Weitergabe

Stand: 22.10.2026. Aus aktuellem Quellcode und lokaler Repository-Konfiguration
abgeleitet; kein Deployment auf einen zweiten Rechner durchgeführt.

## Funktionsübersicht

```mermaid
flowchart TB
    IN["PDFs in der Inbox"] --> ING["Übernahme: Hash, Dublettenprüfung, Aufträge"]
    ING --> OCR["Docling + Apple Vision\nGanzseiten-OCR, Tabellen, Quellen"]
    OCR --> AI["Lokales Sprachmodell\nVorschläge für Inhalt und Metadaten"]
    TAX["Privater Taxonomiekatalog\nPflege über die GUI"] --> AI
    AI --> REV["Dokumentprüfung\nOriginal, OCR, Belege, Korrektur und Freigabe"]
    REV --> SYNC["Persistente Outbox\nÜbertragung und Rückprüfung"]
    SYNC --> PAP["Paperless\nArchiv, native Metadaten und LDI-Zusatzfelder"]
    ING -. "Originalarchivierung kann schon vor Freigabe erfolgen" .-> PAP
    REV --> SEARCH["Freigegebene, berechtigte Belege\nWortsuche + lokale E5-Vektorsuche"]
    SEARCH --> ASK["Lokales Sprachmodell\nAntwort mit Quellen und Originalseiten"]
    WEB["Dokumente befragen / Agenten-Lese-API"] --> SEARCH
```

Die Originalarchivierung und die Freigabe von Metadaten sind getrennt. Das
Original kann bereits in Paperless liegen, während Metadaten noch auf Prüfung
warten. LDI führt die fachliche Einordnung; Paperless ist das Archiv.
Die Synchronisierung ist fachlich unidirektional LDI → Paperless. Rücklesen dient
Abgleich und Konflikterkennung, nicht einer automatischen Übernahme aller
Paperless-Änderungen. Unklar ausgegangene Uploads werden nicht blind wiederholt.

Die semantische Suche verwendet multilingual-e5-small und einen lokalen
SQLite-Vektorcache. Qdrant ist als optionales Compose-Profil vorbereitet, wird
von der aktuellen Suche aber nicht verwendet. Bekannte Korrespondenten können
den Suchraum vorab eingrenzen. Die Antwort nutzt höchstens acht Belegauszüge;
sie ist keine vollständige Bestandsanalyse oder garantierte Archivsumme.

## Laufende Komponenten

| Bereich | Aktueller Aufbau |
|---|---|
| LDI-Webbackend | Python/FastAPI auf dem Mac; Prüfung, Taxonomie und Befragung auf 8092 |
| Administration | Separater lokaler Webdienst auf 8093; verwaltet eigenen Worker |
| OCR-Labor | Separater lokaler Webdienst auf 8091; Granite-Docling nur als Laboralternative |
| Hintergrundarbeit | Inbox-Scanner und Worker, Aufträge in der LDI-Datenbank |
| KI-Antworten und Klassifikation | Vorhandener lokaler OpenAI-kompatibler Modellserver; llama.cpp-Konfiguration separat |
| Embeddings | Transformers/E5 innerhalb von LDI, Modellgewichte privat und offline geladen |
| Docker | PostgreSQL, Redis und Paperless; kein Container für den produktiven Apple-OCR-Worker |
| Datenbanken | Getrennte Datenbanken und Rollen für LDI und Paperless auf einem PostgreSQL-Server |
| LDI-Dateispeicher | Originale, OCR-Artefakte, Modelle, Cache, Protokolle und Browser-Anmeldung unter privatem Datenverzeichnis |
| Paperless-Dateien | Docker-Volumes für Medien, Daten und Export |
| Taxonomie | Private YAML-Dateien mit stabilen IDs; GUI schreibt diese Dateien atomar |
| Authentifizierung | Gemeinsames lokales LDI-Passwort; separate Paperless-Anmeldung; separate Agenten-Tokens |

Die derzeitige Browser-Anmeldung ist ein lokales Konto mit Zugriff auf die
konfigurierten Review-/Operator-Rollen, keine Personenverwaltung für mehrere
Mitarbeiter. Agenten verwenden eigene Lesekonten mit begrenzten Zugriffsbereichen.
Paperless-SSO ist geprüft und möglich, aber noch nicht eingerichtet.

## Was im Repository steckt – und was nicht

Das Repository enthält Programmcode, Oberflächen, Migrationen, Tests,
Beispielkonfigurationen, Docker-Compose und die Python-Lockdatei. Es ersetzt
kein Backup der Dokumente oder Datenbanken. Die aktive private Konfiguration,
Taxonomien, Zugangsdaten, Dokumente, Modellgewichte und Docker-Volumes liegen
außerhalb des Repositories und müssen getrennt behandelt werden.

Am 22. Oktober 2026 geprüft: `git remote -v` liefert keine Einträge;
eine GitHub-Verbindung ist nicht konfiguriert. Branch: `main`.
Anmeldung, Administration, semantische Suche und Taxonomie-Oberfläche sind
Bestandteil des lokal zu sichernden Versionsstands. Prüfumfang und Ergebnisse
stehen in [Kompatibilitätsübersicht](compatibility.md).
Es wurde kein Remote eingerichtet und nichts veröffentlicht.

Vor Weitergabe braucht es einen nachvollziehbaren Release-Stand, Prüfung auf
private Inhalte einschließlich Repository-Historie und eine geeignete Projektlizenz.
Keine bestehenden Daten oder Secrets als Bestandteil eines Quellcodepakets verteilen.
Die momentane Projektvorgabe untersagt Remote/Veröffentlichung; eine private
GitHub-Ablage wäre eine gesondert ausdrücklich zu beauftragende Änderung.

## Drei mögliche Zielbetriebe

| Ziel | Nötige Anpassungen |
|---|---|
| Zweiter Mac, nur dort lokal genutzt | Python-Umgebung aus Lockdatei neu aufbauen; Docker-Stack installieren; Pfade, Modelladressen und Secrets neu einrichten; Modellgewichte gezielt übertragen; OCR und vollständigen Import-/Freigabeablauf testen |
| Büro-Mac als gemeinsamer Server | Zusätzlich HTTPS-Zugang über Reverse Proxy, konfigurierbare URLs, Host-/Origin-Prüfung, sichere Cookies, zuverlässiger Hintergrundstart sowie persönliche Benutzer/Rollen und gegebenenfalls OIDC-SSO |
| Linux-/Windows-Server | Zusätzlich Apple-Vision-Abhängigkeit im OCR-Adapter ersetzen und OCR-/Tabellenqualität neu abnehmen; Mac-spezifischen Starter und Prozessstart ersetzen. Alternativ OCR auf einem separaten Mac lassen, wofür eine explizite sichere Worker-Anbindung nötig wäre |

Nicht einfach die Ports im Netzwerk öffnen. LDI bindet derzeit an Loopback;
Host- und Origin-Prüfungen sowie mehrere Navigationslinks erwarten lokale
Adressen. Für einen Browser auf einem Büro-PC bezeichnet `127.0.0.1` diesen
Büro-PC und nicht den Server. Cookie-Transport und Login-Weiterleitungen müssen
für den tatsächlichen HTTPS-Ursprung ausgelegt werden. Datenbank und Modellports
sollten nicht direkt für die Benutzeroberflächen erreichbar sein müssen.

Der gesamte vorhandene Stack lässt sich nicht unverändert in einen Linux-Container
packen: Der produktive Docling-Adapter verlangt ausdrücklich macOS/OcrMac.
Die Python-`.venv` ebenfalls nicht kopieren, sondern am Ziel aus dem Lockfile
neu erzeugen. Für neue Hardware muss das gewählte Antwortmodell hinsichtlich
Speicherbedarf und Geschwindigkeit geprüft werden; eine feste Mindest-RAM-Zahl
lässt sich ohne Modell-/Parallelitätsentscheidung nicht seriös zusagen.

## Weitergabe oder Umzug unterscheiden

**Neue, leere Büroinstallation:** Code, geprüfte Modellpakete und bewusst
freigegebene Taxonomie-Grundstruktur übertragen. Neue Secrets, neues Paperless-
Dienstkonto und eigene Dokumentbereiche. Keine privaten Archivdaten mitnehmen.

**Umzug des bestehenden Archivs:** LDI-Datenbank, LDI-Dateien, Taxonomie,
Paperless-Datenbank und Paperless-Medien konsistent sichern und gemeinsam
wiederherstellen. Dokument-IDs, Verknüpfungen und Outbox-Zustände erhalten.
Alte Instanz vor dem Wechsel geordnet stoppen, damit zwei Scanner/Worker nicht
unbeabsichtigt parallel auf dasselbe Archiv schreiben. Browser-Sitzungen nicht
als dauerhafte Benutzerberechtigung übernehmen; Passwörter/Tokens bewusst
migrieren oder erneuern.

Es gibt Backup-Skripte, aber sie enthalten teilweise historische Annahmen
(zum Beispiel eine feste Schema-Version im Stack-Manifest). Vor einem echten
Umzug müssen diese auf den aktuellen Stand gebracht und die Wiederherstellung
auf einer isolierten Zielinstallation getestet werden.

## Sinnvoller nächster Meilenstein

Ein überprüfbares Installationspaket für einen zweiten Mac erstellen:
konfigurierbare Basis-URLs, Start als Hintergrunddienst, aktuelle Einrichtungs-
und Wiederherstellungsanleitung, saubere Trennung von Code und privaten Daten,
anschließend Abnahme mit synthetischen Dokumenten. Erst danach Netzwerkzugriff
und persönliche Büro-Konten bzw. gemeinsame Paperless-Anmeldung ergänzen.
