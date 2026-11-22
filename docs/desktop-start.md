# LDI per Doppelklick starten

Im Finder im Projektordner **LDI starten.command** doppelklicken. Die Datei nutzt
immer die Repo-.venv und die bestehende private Serverkonfiguration. Codex muss
weder geöffnet sein noch laufen. Keine neuen Pakete oder Modelle werden geladen.

Der Starter öffnet Docker Desktop, wartet auf die vorhandene LDI-Datenbank und
startet Administration inklusive Worker, Dokumentprüfung, OCR-Labor sowie
Inbox-Überwachung. Er legt keine Container an; der bestehende LDI-Stack muss in
Docker vorhanden sein und starten können. llama.cpp und Hermes werden nicht
verändert oder gestartet. Für KI-Aufträge muss der konfigurierte Modellserver
separat erreichbar sein.

Administration und Dokumentprüfung öffnen sich automatisch im Standardbrowser
mit gültigen Sitzungslinks. Ein weiterer Doppelklick öffnet die laufende Instanz
wieder, statt einen zweiten Satz Dienste anzulegen. Sitzungsdaten und Protokolle
liegen privat unter `data_root/launcher/`, nicht im Git-Repository.

Das Terminalfenster bleibt als LDI-Betriebsfenster geöffnet. **Ctrl+C** beendet
die eigenen LDI-Dienste geordnet; laufende Arbeit darf abschließen. Danach Enter
zum Schließen drücken. Bloßes Schließen eines Browser-Tabs beendet LDI nicht.
Es wird kein automatischer Start bei der macOS-Anmeldung eingerichtet.

Beim ersten Umstieg müssen bisher separat gestartete LDI-Oberflächen und Worker
beendet sein. Belegte Ports 8091–8093 meldet der Starter, ohne fremde Prozesse
zu beenden. Ein separat laufender Inbox-Watcher sollte ebenfalls vorher beendet
werden. Nicht zusätzlich `ldi worker` oder `ldi scan --watch` starten.

Prüfung: synthetische Tests für belegte Ports, Wiederöffnung einer vorhandenen
Starter-Sitzung und Verweigerung ungültiger Browserzugänge; Shell-Syntax und
Python-Typprüfung. Der produktive Start per Finder wird vom Benutzer ausgeführt.
