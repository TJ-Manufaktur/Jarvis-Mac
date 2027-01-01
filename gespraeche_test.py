"""Test fuer gespraeche.py (ohne Oberflaeche, ohne Netz)."""
import sys
import tempfile
import time

import gespraeche as g


def test():
    with tempfile.TemporaryDirectory() as basis:
        gid = g.neue_id()
        assert g.speichern(basis, "haupt", gid, [("assistant", "Hallo")]) is None, "ohne Nutzerfrage nichts speichern"
        titel = g.speichern(basis, "haupt", gid, [("user", "Wie wird das Wetter morgen in Berlin und brauche ich "
                                                           "einen Schirm fuer den Weg zur Arbeit?"),
                                                  ("assistant", "Morgen regnet es, nimm einen Schirm mit."),
                                                  ("tool", "geheim")])
        assert titel.startswith("Wie wird das Wetter") and len(titel) <= g.TITEL_LAENGE
        d = g.laden(basis, "haupt", gid)
        assert [n["rolle"] for n in d["nachrichten"]] == ["user", "assistant"], "nur Text von Nutzer/Assistent"
        assert g.speichern(basis, g.GAST, g.neue_id(), [("user", "x")]) is None, "Gast wird nie gespeichert"
        time.sleep(0.01)
        gid2 = g.neue_id()
        g.speichern(basis, "haupt", gid2, [("user", "Rezept fuer Pfannkuchen")])
        assert [e["id"] for e in g.liste(basis, "haupt")] == [gid2, gid], "neueste zuerst"
        assert [e["id"] for e in g.liste(basis, "haupt", "schirm")] == [gid], "Suche im Text"
        assert g.liste(basis, "freundin") == [], "Profile getrennt"
        assert g.umbenennen(basis, "haupt", gid, "Wetter Berlin")
        g.speichern(basis, "haupt", gid, [("user", "neu")])
        assert g.laden(basis, "haupt", gid)["titel"] == "Wetter Berlin", "eigener Titel bleibt"
        try:
            g.laden(basis, "haupt", "../../etc/passwd")
            raise AssertionError("Pfad aus der ID darf nicht aus dem Ordner fuehren")
        except ValueError:
            pass
        assert g.anzahl(basis) == 2
        assert g.aufraeumen(basis, 0) == 0
        assert g.loeschen(basis, "haupt", gid2) and g.anzahl(basis) == 1
        assert g.alle_loeschen(basis) == 1 and g.anzahl(basis) == 0
        assert g.datum_text(time.time()).startswith("heute")


if __name__ == "__main__":
    try:
        test()
    except AssertionError as e:
        print("NICHT BESTANDEN:", e)
        sys.exit(1)
    print("Gespraeche-Test BESTANDEN")
