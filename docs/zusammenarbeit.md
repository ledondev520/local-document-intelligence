# Zusammenarbeit über GitHub

Gilt für alle Sitzungen, ob Codex, Claude oder von Hand. Offene Aufgaben stehen in den
[GitHub-Issues](https://github.com/pipedreams-zz/local-document-intelligence/issues),
Änderungen kommen als Pull Request. Zusammengeführt wird nur durch den Betreiber.

## Das Repository ist öffentlich

In Issues, Kommentaren, Branches und PRs keine internen Hostnamen, IP-Adressen, Tokens,
Personennamen, Logs mit echten Daten oder Inhalte echter Dokumente. Standortbezogenes
bleibt in der privaten Betriebsdokumentation. Sicherheitslücken nicht als Issue
veröffentlichen, sondern zuerst dem Betreiber melden. Commits mit der
Noreply-Adresse von GitHub anlegen, vorher `git config user.email` prüfen.

## Ablauf

1. **Suchen:** Offene und geschlossene Issues prüfen. Passt eines, dort kommentieren.
   Sonst ein neues anlegen: ein Problem je Issue, mit „Fertig, wenn“.
2. **Übernehmen:** Label `status: in Arbeit` setzen und kommentieren, welche Sitzung auf
   welchem Branch arbeitet. Trägt das Issue das Label schon, nicht parallel beginnen.
3. **Umsetzen:** Branch von aktuellem `main`, Name `fix/12-kurztitel`, `feat/…` oder
   `docs/…`. Nur dieses Issue ändern. Was nebenbei auffällt, wird ein neues Issue.
4. **PR:** `Closes #12` angeben, wenn das Issue damit erledigt ist, sonst `Refs #12`.
   Tests nennen; synthetische Tests und Live-Abnahme getrennt ausweisen.
5. **Abgeben:** Bleibt die Arbeit liegen, Stand kommentieren und das Label entfernen.

## Labels

- `prio: hoch` als Nächstes, `prio: später` nicht dringend, ohne Angabe dazwischen.
- `status: in Arbeit`, `status: blockiert` (Grund steht im Issue).
- `bereich: …` für das Thema, `abnahme` für Prüfungen in einer echten Installation.
- `bug`, `enhancement`, `documentation` für die Art.

## Abgleich mit dem privaten Entwicklungsrepo

Die Hauptentwicklung läuft in einem privaten Arbeitsbaum. GitHub erhält daraus einen
bereinigten Export. **Der Export ersetzt Dateien und würde zusammengeführte PRs
rückgängig machen, wenn sie vorher nicht übernommen wurden.** Deshalb:

- Vor Arbeitsbeginn und vor jedem Export `main` von GitHub holen und alle neuen
  Änderungen in den privaten Arbeitsbaum übernehmen.
- Beim Vergleich von Export und öffentlichem Checkout darf keine Änderung aus einem PR
  verschwinden, auch nicht unter `.github` und `docs`.
- Auch Änderungen aus dem privaten Arbeitsbaum als Branch mit PR einreichen und die
  Issues darin verlinken. Direkte Pushes auf `main` nur für einen freigegebenen Release.
- `EXPORT-MANIFEST.json` in PRs nicht anfassen. Es wird beim nächsten Export neu erzeugt;
  bis dahin schlägt `scripts/verify_release.py` erwartungsgemäß fehl. Einen Tag deshalb
  erst nach einem neuen Export setzen.

Der Ablauf für Veröffentlichungen steht in [release-vorbereitung.md](release-vorbereitung.md).
