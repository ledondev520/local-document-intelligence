# Projektgrenzen
- Kommunikation und Betriebsdokumentation auf Deutsch.
- Python ausschließlich über Repo-.venv; Lockdatei erhalten.
- llama.cpp, Hermes-Modellkonfiguration und bestehende Prozesse niemals umkonfigurieren.
- Kein Ollama, kein Cloud-Fallback, keine automatischen Modell-Downloads.
- Secrets/echte Dokumente nicht in Git; kein Remote und keine Veröffentlichung.
- Remote-Schreiboperationen brauchen persistente Outbox; unklarer Uploadausgang darf keinen blinden Retry erzeugen.
- Rechte und aktive Generation vor Ausgabe prüfen; manuelle Reviewwerte erhalten.
- Tests mit synthetischen Daten; Live-Abnahme und Fake-Tests getrennt ausweisen.
