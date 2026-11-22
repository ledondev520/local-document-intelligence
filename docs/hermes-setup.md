# Hermes-Anbindung

Das Paket liegt unter `integrations/hermes/local-document-intelligence/`.
Format gegen offizielle [Hermes-Skill-Dokumentation](https://hermes-agent.nousresearch.com/docs/developer-guide/creating-skills/)
und lokale Skill-Discovery geprüft. Lokaler Checkout am 10.10.2026:
`abandoned-rc.3-v0.21.7-31-g9d05e7ff92` (Commitkennung, keine Aussage über stabile Releaseversion).
Es wurden nur Skill-Lader/Versionskennung gelesen, keine Modellsettings verändert.

Die Installation wurde **nicht aktiviert**. Eine idempotente explizite Installation:

```sh
.venv/bin/python scripts/install_hermes_skill.py --skills-dir "$HOME/.hermes/skills"
```

Bestehender identischer Skill bleibt erhalten; abweichender Skill wird nicht
überschrieben. Bei aktivem Hermes-Profil dessen tatsächlichen Skills-Pfad verwenden.
Alternativ dokumentiertes `skills.external_dirs` auf das Repo-Integrationsverzeichnis
setzen; das ist eine bewusste lokale Aktivierung, kein automatischer Konfigurationseingriff.

Hermes muss den Wrapper mit dem **Repo-Python** ausführen:

```text
$HOME/Documents/coding/localdocumentintelligence/.venv/bin/python
<installierter Skill>/scripts/ldi_read.py search
```

`LDI_CLIENT_CONFIG` zeigt auf die externe `read-client.yaml` (Modus 600). Keine
Server-Konfigurationsdatei mit DB-/Paperless-Secrets an Hermes übergeben. Nur den
Konfigurationspfad, niemals den Token, im Ausführungsumfeld bereitstellen.

JSON über stdin:

```json
{"query":"Rechnung"}
```

Für `status`/`sources`: `{"document_id":"gültige-uuid"}`. CLI-Äquivalente sind
`ldi hermes search`, `ask`, `sources`, `status`. Alle Befehle sind implementiert;
Such-/Status-/Quellenwrapper wurden mit einer echten lokalen Demo-API geprüft.
Ask-Request/Zitierprüfungen sind zusätzlich über injizierte Modelladapter getestet.

Der Skill erklärt Quellenpflicht, Nichtwissen und Prompt-Injection-Grenzen. API-Rollen
und Domänenrechte bleiben die Sicherheitsgrenze. Hermes-read darf weder Reviews
lesen/ändern noch Retry/Intake/Betriebsaktionen ausführen. Seine vier Wrapperaktionen
bieten keine allgemeinen Shell-/HTTP- oder SQL-Funktionen.

## Zugang über die lokale Weboberfläche (19.10.2026)

Der Doppelklick-Starter bietet jetzt zusätzlich die eingeschränkte Leseschnittstelle
auf `http://127.0.0.1:8092/v1` an. In der privaten `read-client.yaml` diese API-Basis
setzen; ein separater API-Prozess auf 8090 ist dann nicht nötig. Das bestehende
Lesetoken und seine Zugriffsbereiche bleiben erhalten. Es werden keine
Hermes-Konfiguration und keine Modellkonfiguration geändert. Details und Grenzen:
[Dokumente befragen](knowledge-ui.md).
