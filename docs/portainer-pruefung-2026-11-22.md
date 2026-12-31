# Portainer-Stack: Prüfung vom 22. November 2026

## Ergebnis

Die neue Datei `infra/portable/portainer-easy.yml` wurde als Docker-Compose-Stack
auf Linux/ARM64 getestet. Dabei wurde kein bestehendes LDI-Volume und kein
Produktivcontainer verwendet.

Das Image `ldi-portainer-test:20261122` wurde aus dem aktuellen Quellstand gebaut.
Image-Digest: `sha256:d2b0be29dadbcbe26952ee91a2a7d1d9a544b8701772d6b5f43f1d4d0891d85f`.

## Tatsächlich geprüfter Ablauf

- Neues, isoliertes Proxy-Testnetz und frisches benanntes Volume.
- Start mit der tatsächlichen Stackdatei; nur ein temporärer Loopback-Testport
  wurde per Override ergänzt. Keine bestehende Traefik-Konfiguration geändert.
- Automatische Einrichtung, ohne vorherige Host-Verzeichnisse oder Setup-Aufruf.
- Container läuft als UID 1000; Root-Dateisystem schreibgeschützt.
- Anonymer Adminzugriff abgewiesen.
- Einmaliger Einrichtungscode und Passwort-Anmeldung erfolgreich.
- Administration und OCR-Profil-API erreichbar.
- Containerneustart: Konfiguration und Browser-Sitzung bleiben erhalten.
- Einrichtungscode nach Passwortvergabe nicht erneut verfügbar.
- Anschließend ausschließlich die erzeugten Testcontainer, Testvolumes und
  das Testnetz entfernt.

Die synthetischen Unit-Tests prüfen zusätzlich ungültige Parameter, unvollständige
Installationen, Dateirechte, optionale Dienstkonfiguration und den Schutz vor
Überschreiben bzw. unbemerktem Hostnamenwechsel. Es wurden keine echten Dokumente
verarbeitet und keine Modellgewichte heruntergeladen.

## Noch offen

Dies ist ein echter Compose-/Container-Test, keine Bedienprüfung der Portainer-UI
auf dem Zielhost und keine Abnahme der jeweiligen HAProxy-/Traefik-Kette. Linux/AMD64 und
der Zugang zu Mac-OCR, Modellserver und Paperless sind am Zielstandort zu prüfen.

Ein öffentliches Registry-Image wurde nicht veröffentlicht. Für den Zielhost muss
zunächst ein zur Hostarchitektur passendes Image bereitgestellt werden.
Das Quellpaket allein wird durch Einfügen der Stackdatei nicht zum Image.
