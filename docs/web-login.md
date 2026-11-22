# Lokale Anmeldung

Die Webdienste aus dem Doppelklick-Starter sowie `ldi review-ui`, `ldi admin-ui`
und `ldi ocr-ui` verwenden einen gemeinsamen Passwortzugang. Die Anmeldung unter
http://127.0.0.1:8092/login gilt auch für Administration (8093) und OCR-Labor (8091).
Immer denselben Hostnamen verwenden: `localhost` und `127.0.0.1` haben getrennte Cookies.

## Einrichtung und Betrieb

Einmalig wird über einen privaten Einrichtungslink ein Passwort mit mindestens
12 Zeichen festgelegt. Der zufällige Einrichtungsschlüssel liegt vor der Einrichtung
in `web-auth/account.json` unter dem privaten LDI-Datenverzeichnis. Nur ein lokaler
Benutzer mit Dateizugriff kann ihn lesen. Der Link verwendet `/login#setup=…`;
der Browser entfernt den Schlüssel sofort aus der Adresszeile. Nach der Einrichtung
ist dieser Schlüssel ungültig. Passwort nicht in Chat, Protokolle oder Git kopieren.

Danach reicht die normale lokale Adresse. Ein Browser-Cookie gilt für 12 Stunden.
„Abmelden“ widerruft diese Sitzung auch serverseitig für alle drei Oberflächen.
Alte Starter-Sitzungslinks gewähren keinen direkten Browserzugang mehr.
Es gibt ein lokales Benutzerkonto mit Zugriff auf die bereits konfigurierten
Review- und Operator-Rollen. Das ist keine Mehrbenutzerverwaltung. Die bestehenden
Dokument-Zugriffsbereiche bleiben wirksam.

LDI muss weiterhin gestartet sein. Der Login startet keinen abgeschalteten Rechner
oder Dienst. Der Doppelklick-Starter bleibt zum Starten/erneuten Öffnen verfügbar;
automatischer Start bei macOS-Anmeldung ist eine separate Betriebsentscheidung.

## Sicherheit und Wiederherstellung

Gespeichert werden ein gesalzener scrypt-Passwort-Hash und Hashes zufälliger
Sitzungsschlüssel, keine Klartextpasswörter. Private Datei: Modus 0600. Sitzungen
überleben einen Dienstneustart. Nach fünf Fehlversuchen gilt eine Wartezeit von
fünf Minuten. Schreibzugriffe mit Cookie verlangen den passenden Origin-Header;
fremde Hostnamen werden abgewiesen. Cookie: HttpOnly, SameSite=Strict.
Die Installation bindet ausschließlich an Loopback und verwendet lokales HTTP.
Sie ist nicht für Freigabe im Netzwerk vorgesehen; dafür ist HTTPS erforderlich.

Bei vergessenem Passwort alle LDI-Webdienste geordnet beenden, die private
`web-auth/account.json` gesichert aus dem aktiven Verzeichnis entfernen und neu
starten. Das verwirft sämtliche Browser-Sitzungen und erzeugt einen neuen
Einrichtungsschlüssel. Dokumente, Taxonomien und API-Konten bleiben unverändert.

Hermes verwendet weiterhin seinen eigenen eingeschränkten Bearer-Lesezugang
unter `/v1`. Browser-Cookies geben einem Agenten keine API-Berechtigung.
Die App-Factories dienen auch isolierten Tests; die produktiven Einstiegspunkte
in Launcher und CLI installieren ausdrücklich `install_auth`.

## Prüfung

Synthetisch getestet: Einrichtung, Hashspeicherung, Einmalschlüssel, Anmelden,
portübergreifende Sitzung, Abmelden/Widerruf, Ablauf, Ratenbegrenzung, Host- und
Origin-Schutz, gesperrte alte Sitzungstokens, getrennte Agentenberechtigungen.
Die Live-Einrichtung des persönlichen Passworts erfolgt durch den Benutzer.
