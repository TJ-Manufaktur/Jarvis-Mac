"""Test des Coding-Modells (Erkennung und Auswahl) ohne KI und ohne Internet."""
import modellwahl as m

JA = ["Schreib mir ein Python-Skript, das meine Fotos umbenennt", "Warum kommt bei mir ein KeyError in Zeile 12?",
      "Mein ESP32 startet nicht, was mache ich falsch?", "import pandas as pd funktioniert nicht",
      "Wie sortiere ich eine Liste in JavaScript?", "Was bedeutet der Traceback hier",
      "Kannst du die Funktion so umbauen, dass sie eine Klasse nutzt?", "npm install schlaegt fehl",
      "Hilf mir bei meinem Metin2-Quellcode, der Compiler meckert",
      "Wie schreibe ich eine SQL-Abfrage fuer alle Kunden aus Berlin?", "print(x) gibt nichts aus",
      "```\nfor i in range(3): pass\n```"]
NEIN = ["Wie wird das Wetter morgen?", "Schalte das Licht im Wohnzimmer an", "Erinnere mich um 8 an den Server Termin",
        "Spiel Musik von Queen", "Hallo Lexi", "Nachrichten ueber Terror in der Welt", "Import von Autos aus China steigt",
        "Ich habe eine Fehlermeldung beim Drucker", "Wie heisst der Bug in Iron Man 3?",
        "Erstelle eine Einkaufsliste mit Milch und Brot", "Wie spaet ist es in New York?", "Was kostet ein Doener(gross)?",
        "Fuer morgen bitte einen Wecker um 7", ""]


def pruefen():
    falsch_nein = [t for t in JA if not m.ist_coding(t)]
    falsch_ja = [t for t in NEIN if m.ist_coding(t)]
    assert not falsch_nein and not falsch_ja, (falsch_nein, falsch_ja)
    assert m.ist_nachfrage("und jetzt das Ganze in JavaScript?") and not m.ist_nachfrage("Wie wird das Wetter?")
    cfg = {"anbieter": "gemini", "model": "gemini-x", "coding_aktiv": True, "coding_anbieter": "ollama",
           "coding_modell": "qwen3-coder:30b"}
    neu, coding = m.waehlen(cfg, "Schreib mir ein Python-Skript")
    assert coding and neu["anbieter"] == "ollama" and neu["model"] == "qwen3-coder:30b" and cfg["model"] == "gemini-x"
    assert m.waehlen(cfg, "Wie wird das Wetter?") == (cfg, False)
    assert m.waehlen(cfg, "und jetzt in Rust?", vorher_coding=True)[1]
    assert not m.waehlen(dict(cfg, coding_aktiv=False), "Python-Skript bitte")[1]
    # anderer Anbieter mit Schluessel geht nicht (nur ein Schluessel gespeichert) -> normal bleiben
    assert not m.gilt(dict(cfg, coding_anbieter="openrouter"))
    assert m.gilt(dict(cfg, anbieter="openrouter", coding_anbieter="gleich", coding_modell="qwen/qwen3-coder"))
    assert m.coding_cfg(dict(cfg, coding_anbieter="gleich"))["anbieter"] == "gemini"
    return True


if __name__ == "__main__":
    print("BESTANDEN" if pruefen() else "FEHLER")
