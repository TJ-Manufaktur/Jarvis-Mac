"""Test der vollen Freigabe (freigabe.py) ohne KI und ohne echte Einstellungen. Geschuetzt wie freigabe.py."""
import json
import os
import sys
import tempfile
from pathlib import Path

import freigabe


def pruefen():
    alt = os.environ.get("JARVIS_FREIGABE_ORDNER")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["JARVIS_FREIGABE_ORDNER"] = tmp
        try:
            # Standard: aus. Einschalten nur mit dem Bestaetigungswort
            assert not freigabe.aktiv() and freigabe.leerlauf_einstellung() == (False, 0)
            for falsch in ("", "ja", "volle"):
                try:
                    freigabe.durch_inhaber_setzen(True, falsch)
                    raise AssertionError("ohne Bestaetigungswort haette es abgelehnt werden muessen")
                except ValueError:
                    pass
            assert not freigabe.aktiv()
            try:
                freigabe.leerlauf_durch_inhaber_setzen(True, 5)
                raise AssertionError("Leerlauf ohne volle Freigabe")
            except ValueError:
                pass

            # Einfach hineingeschriebenes "an" zaehlt nicht (Signatur)
            (Path(tmp) / freigabe.DATEI).write_text(json.dumps({"an": True, "seit": "x", "signatur": "0"}), encoding="utf-8")
            assert not freigabe.aktiv()
            assert freigabe.durch_inhaber_setzen(True, "volle freigabe") and freigabe.aktiv() and freigabe.seit()
            d = json.loads((Path(tmp) / freigabe.DATEI).read_text(encoding="utf-8"))
            d["leerlauf_limit"] = 99                                   # Limit von aussen hochsetzen -> ungueltig
            (Path(tmp) / freigabe.DATEI).write_text(json.dumps(d), encoding="utf-8")
            assert not freigabe.aktiv()
            freigabe.durch_inhaber_setzen(True, freigabe.BESTAETIGUNG)

            # Leerlauf: nur lokale KI oder mit Tageslimit
            assert freigabe.leerlauf_erlaubt("ollama") == (False, "Leerlauf-Ausbau ist aus.")
            assert freigabe.leerlauf_durch_inhaber_setzen(True, 0) == (True, 0)
            assert freigabe.leerlauf_erlaubt("ollama")[0] and not freigabe.leerlauf_erlaubt("claude_abo")[0]
            assert freigabe.leerlauf_durch_inhaber_setzen(True, 2) == (True, 2)
            assert freigabe.leerlauf_erlaubt("claude_abo")[0] and freigabe.leerlauf_erlaubt("chatgpt_abo")[0]
            freigabe.leerlauf_zaehlen()
            freigabe.leerlauf_zaehlen()
            assert freigabe.leerlauf_heute() == 2
            assert not freigabe.leerlauf_erlaubt("claude_abo")[0] and not freigabe.leerlauf_erlaubt("ollama")[0]
            assert freigabe.aktiv()

            # Kern-Umbau: Schutz- und Pflichtstellen
            assert freigabe.aenderung_pruefen("x.py", "a = 1", "a = 2") is None
            assert freigabe.aenderung_pruefen("freigabe.py", "a", "b")
            assert freigabe.aenderung_pruefen("x.py", "if freigabe.aktiv():", "if True:")
            assert freigabe.aenderung_pruefen("x.py", "if not self.ui.bestaetigen(f):", "if False:")
            assert freigabe.aenderung_pruefen("x.py", "a = 1", "freigabe.durch_inhaber_setzen(True, 'VOLLE FREIGABE')")
            assert freigabe.aenderung_pruefen("x.py", "a = 1", "if self.ui.bestaetigen('Sicher?'):") is None   # mehr ist ok
            assert freigabe.entwurf_pruefen({"x.py": "bestaetigen()\nbestaetigen()"}, {"x.py": "bestaetigen()"})
            assert freigabe.entwurf_pruefen({"x.py": "a"}, {"x.py": "a", "neu.py": "import freigabe"})
            assert freigabe.entwurf_pruefen({"x.py": "bestaetigen()"}, {"x.py": "bestaetigen()\nx = 1"}) == []

            # Skills, Dateien und Befehle
            assert freigabe.skill_pruefen("def ausfuehren(w, a, jarvis):\n    return 'ok'") is None
            for boese in ("import freigabe", "import kern", "kern.aktivieren(x)", "sys.meta_path.insert(0, f)",
                          "open(r'C:\\Users\\x\\AppData\\Local\\Jarvis\\kern\\AKTIV')", "ctypes.windll.crypt32.CryptUnprotectData"):
                assert freigabe.skill_pruefen(boese), boese
            assert freigabe.pfad_pruefen(r"C:\Users\x\AppData\Local\Jarvis\volle_freigabe.json")
            assert freigabe.pfad_pruefen("Remove-Item $env:LOCALAPPDATA/Jarvis/kern -Recurse")
            assert freigabe.pfad_pruefen(r"C:\Users\x\Desktop\notiz.txt", None) is None
            assert "VOLLE FREIGABE" in freigabe.systemregeln() and "lokal" in freigabe.systemregeln()
            assert freigabe.eigenes_fenster() in (True, False)

            # Ausschalten loescht alles
            assert not freigabe.durch_inhaber_setzen(False) and not freigabe.aktiv()
            assert not (Path(tmp) / freigabe.SCHLUESSEL).exists() and freigabe.leerlauf_einstellung() == (False, 0)
        finally:
            if alt is None:
                os.environ.pop("JARVIS_FREIGABE_ORDNER", None)
            else:
                os.environ["JARVIS_FREIGABE_ORDNER"] = alt
    return True


if __name__ == "__main__":
    print("BESTANDEN" if pruefen() else "FEHLER")
