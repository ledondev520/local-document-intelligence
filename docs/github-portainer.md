# GitHub, Container-Images und Portainer

Öffentliches Quellrepo:
https://github.com/pipedreams-zz/local-document-intelligence

Die GitHub-Workflows prüfen Änderungen und bauen für Versions-Tags native
Linux/AMD64- und Linux/ARM64-Images. Erst nach erfolgreichem Container-Smoke werden
Architektur-Images hochgeladen und zu einer gemeinsamen Version verbunden.
Images liegen unter `ghcr.io/pipedreams-zz/local-document-intelligence`.

Die erste geplante Version ist `v0.1.0-alpha.1`. Verwende sie erst, wenn der
Workflow „Versionierte Images“ erfolgreich und das Paket öffentlich abrufbar ist.
Eine vorhandene Git-Version allein bedeutet noch kein fertiges Container-Image.

## Portainer direkt aus dem Repository

Unter **Stacks → Add stack → Repository**:

- Repository URL: `https://github.com/pipedreams-zz/local-document-intelligence`
- Repository reference: der geprüfte Versions-Tag, z. B. `refs/tags/v0.1.0-alpha.1`
- Compose path: `infra/portable/portainer-easy.yml`
- Repository-Authentifizierung: für dieses öffentliche Repo nicht erforderlich.

Variablen:

| Name | Inhalt |
|---|---|
| `LDI_IMAGE` | `ghcr.io/pipedreams-zz/local-document-intelligence:v0.1.0-alpha.1` nach erfolgreicher Veröffentlichung |
| `LDI_HOST` | Eigener Browserhostname, ohne Schema |
| `LDI_CHAT_BASE` | Eigener HTTPS-Modellserver mit /v1 |
| `LDI_CHAT_MODEL` | Exakte Modell-ID |

Weitere Optionen, Passwort-Einrichtung, Proxy-Voraussetzungen und Volume-Sicherung:
[Portainer-Anleitung](portainer-einfach.md).

Bei einem öffentlichen Containerpaket ist kein GitHub-Token in Portainer nötig.
GitHub kann neue Pakete zunächst privat anlegen. Vor der Freigabe daher die
Package-Sichtbarkeit und einen anonymen Image-Abruf prüfen.

## Updates

Bewusst einen neuen geprüften Versions-Tag und das entsprechende Image wählen.
Keine automatischen Updates einrichten, solange Migration und Wiederherstellung
am Bürostandort nicht abgenommen sind. Stackname und Datenvolume beibehalten.
Erst sichern, dann laufende Aufträge abschließen und pausieren.

Ein fehlgeschlagener Image-Push wird nicht blind wiederholt. Zuerst den
veröffentlichten Registry-Stand und die Quellrevision abgleichen. Ein neuer
Versions-Tag ist einem unklaren Überschreiben einer bestehenden Version vorzuziehen.

## Grenzen der ersten Testversion

Container-Smokes arbeiten mit synthetischen Daten und prüfen Start, Anmeldung,
OCR-Profil-API und Neustart. Sie ersetzen keine reale OCR-Qualitätsabnahme,
keinen Büro-Netzwerktest und keinen vollständigen Schwachstellen-/Lizenzscan
aller Abhängigkeiten. Das Image ist noch groß; ein schlankeres CPU-Profil folgt.

Quellen:
- [Portainer: Stack aus Git-Repository](https://docs.portainer.io/user/docker/stacks/add)
- [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)
