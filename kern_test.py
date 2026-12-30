"""Test des Kern-Umbaus ohne KI, ohne Internet und ohne echten Neustart.

Prueft den Ablauf des Inhabers: Quellcode einlesen (nie herunterladen) -> Quellcode_backup -> Umbau ->
Quellcode_start_backup -> Neustart -> Diagnose -> Backup weiterschieben bzw. wiederherstellen."""
import importlib
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

import kern

V = "9.9.9-test"
ORIGINAL = 'APP_VERSION = "9.9.9-test"\n'
RECHNER = 'def gruss():\n    return "Hallo"\n\n\ndef zahl():\n    return 1\n'


def _zip_bauen(ordner, version=V):
    z = Path(ordner) / f"quellcode_{version}.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Jarvis/assistent.py", ORIGINAL.replace(V, version))
        f.writestr("Jarvis/rechner_kt.py", RECHNER)
        f.writestr("Jarvis/updater.py", "X = 1\n")
        f.writestr("Jarvis/CLAUDE.md", "# Bauplan\n")
        f.writestr("Jarvis/tools/fremd.py", "Y = 1\n")            # Unterordner werden nicht uebernommen
        f.writestr("Jarvis/notizen.txt", "nur Daten\n")
    return z


def _ki(antworten, gesehen):
    def ki(nachrichten):
        gesehen.append(nachrichten[-1]["content"])
        return antworten.pop(0)

    return ki


def _antworten(neu_text):
    return [json.dumps({"dateien": ["rechner_kt.py"], "suchbegriffe": ["def gruss"]}),
            "```json\n" + json.dumps({"zusammenfassung": f"Gruss lautet jetzt {neu_text}", "aenderungen": [
                {"datei": "rechner_kt.py", "alt": "def gruss():\n    return ",
                 "neu": f'def gruss():\n    return "{neu_text}"\n    return '}]}) + "\n```"]


def pruefen():
    alt_meta = list(sys.meta_path)
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, kern._KernFinder)]   # laeuft evtl. selbst im Entwurf
    alt_umgebung = {k: os.environ.pop(k) for k in ("JARVIS_KERN_PFAD", "JARVIS_KERN_AUS", "JARVIS_KERN_BASIS")
                    if k in os.environ}
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["JARVIS_KERN_BASIS"] = str(Path(tmp) / "kern")
        try:
            # Ohne Quellcode: keine Umbauten, nur Skills
            ok, text = kern.umbauen(lambda n: "", V, "Begruessung soll Servus sagen")
            assert not ok and "nur Skills" in text and not kern.quellcode_vorhanden(V)
            assert "nur Skills" in kern.zustand_text(V)

            # Einlesen: falsche Version abgelehnt, ZIP mit Ober-Ordner, nur .py und CLAUDE.md des Hauptordners
            try:
                kern.einlesen(_zip_bauen(tmp, "1.0.0"), V)
                raise AssertionError("falsche Version haette abgelehnt werden muessen")
            except ValueError as e:
                assert "1.0.0" in str(e)
            assert kern.einlesen(_zip_bauen(tmp), V) == 3
            assert kern.quellcode_vorhanden(V)
            namen = sorted(p.name for p in kern.quelle().iterdir())
            assert namen == ["CLAUDE.md", "assistent.py", "rechner_kt.py", "updater.py"], namen
            assert not kern.backup().exists() and not kern.ist_aktiv()

            # Ersetzungen: genau einmal, geschuetzte Dateien tabu, neue Dateien moeglich
            dateien = kern.aktuelle_dateien()
            neu, ge = kern.anwenden(dateien, [{"datei": "rechner_kt.py", "alt": 'return "Hallo"', "neu": 'return "X"'}])
            assert 'return "X"' in neu["rechner_kt.py"] and ge == {"rechner_kt.py"}
            for falsch in ([{"datei": "rechner_kt.py", "alt": "return", "neu": "x"}],          # kommt mehrfach vor
                           [{"datei": "rechner_kt.py", "alt": "gibtsnicht", "neu": "x"}],
                           [{"datei": "updater.py", "alt": "X = 1", "neu": "X = 2"}],             # geschuetzt
                           [{"datei": "../boese.txt", "neu_datei": "x"}]):
                try:
                    kern.anwenden(dateien, falsch)
                    raise AssertionError(f"haette abgelehnt werden muessen: {falsch}")
                except kern.AenderungsFehler:
                    pass
            for schutz in ([{"datei": "rechner_kt.py", "alt": 'return "Hallo"', "neu": "freigabe.durch_inhaber_setzen(True)"}],
                           [{"datei": "freigabe.py", "neu_datei": "X = 1\n"}]):
                try:
                    kern.anwenden(dateien, schutz)
                    raise AssertionError(f"Schutz haette greifen muessen: {schutz}")
                except kern.AenderungsFehler:
                    pass
            assert {"freigabe", "kern", "updater"} <= kern.GESCHUETZTE_MODULE
            (kern.quelle() / "freigabe.py").write_text("GEFAELSCHT = True\n", encoding="utf-8")
            assert "freigabe" not in kern._KernFinder(kern.quelle()).namen       # immer das Original
            (kern.quelle() / "freigabe.py").unlink()
            assert kern.json_aus('Klar:\n```json\n{"a": [1, 2]}\n```') == {"a": [1, 2]}
            assert "    2|" in kern.ausschnitte(dateien["rechner_kt.py"], ['return "Hallo"'])

            # 1. Umbau: Fehlerrunde, dann richtig. Backup vorher, Start-Backup vor dem Neustart
            gesehen, geprueft = [], []
            antworten = _antworten("Servus")
            antworten.insert(1, json.dumps({"zusammenfassung": "x", "aenderungen": [
                {"datei": "rechner_kt.py", "alt": "gibtsnicht", "neu": ""}]}))

            def pruefen_fake(ordner):
                geprueft.append(Path(ordner).name)
                return True, "OK\nBESTANDEN"

            ok, text = kern.umbauen(_ki(antworten, gesehen), V, "Begruessung soll Servus sagen", pruefen=pruefen_fake)
            assert ok and "Servus" in text, text
            assert "Bauplan" in gesehen[0] and "nicht" in gesehen[2] and geprueft == ["entwurf"]
            assert '"Hallo"' in (kern.backup() / "rechner_kt.py").read_text(encoding="utf-8")         # alter Stand
            assert '"Servus"' in (kern.start_backup() / "rechner_kt.py").read_text(encoding="utf-8")  # neuer Stand
            assert '"Servus"' in (kern.quelle() / "rechner_kt.py").read_text(encoding="utf-8")
            assert kern.ist_aktiv() and kern.diagnose_offen() and kern.geaenderte_dateien() == ["rechner_kt.py"]
            assert not (kern.basis() / "entwurf").exists()
            ok, text = kern.umbauen(lambda n: "", V, "noch ein Umbau waehrend der Diagnose")
            assert not ok and "Diagnose" in text

            # Neustart: geaenderte Datei hat Vorrang vor dem Original
            sys.modules.pop("rechner_kt", None)
            assert kern.umleiten(V) and importlib.import_module("rechner_kt").gruss() == "Servus"

            # Diagnose bestanden: Quellcode_backup weg, Quellcode_start_backup heisst jetzt Quellcode_backup
            ok, meldung = kern.diagnose_abschliessen(True)
            assert ok and "bestanden" in meldung and not kern.diagnose_offen()
            assert not kern.start_backup().exists()
            assert '"Servus"' in (kern.backup() / "rechner_kt.py").read_text(encoding="utf-8")

            # 2. Umbau baut direkt auf dem neuen Stand auf, Diagnose scheitert -> zurueck auf "Servus"
            ok, text = kern.umbauen(_ki(_antworten("Moin"), []), V, "Begruessung soll Moin sagen", pruefen=pruefen_fake)
            assert ok and '"Moin"' in (kern.quelle() / "rechner_kt.py").read_text(encoding="utf-8")
            ok, meldung = kern.diagnose_abschliessen(False, "Fehler beim Start")
            assert not ok and "wiederhergestellt" in meldung
            assert '"Servus"' in (kern.quelle() / "rechner_kt.py").read_text(encoding="utf-8")
            assert '"Moin"' not in (kern.quelle() / "rechner_kt.py").read_text(encoding="utf-8")
            assert kern.backup().exists() and not kern.start_backup().exists() and not kern.diagnose_offen()
            assert kern.ist_aktiv()

            # Absturzschutz: zwei Starts ohne "ok" -> letzter funktionierender Stand (Backup)
            kern.umbauen(_ki(_antworten("Kaputt"), []), V, "Begruessung soll Kaputt sagen", pruefen=pruefen_fake)
            kern.start_merken()
            kern.start_merken()
            sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, kern._KernFinder)]
            kern.umleiten(V)
            assert '"Servus"' in (kern.quelle() / "rechner_kt.py").read_text(encoding="utf-8")
            assert "zweimal" in kern.hinweis_abholen() and kern.hinweis_abholen() == ""

            # Abschalten per Umgebungsvariable, Original, neue Version nach offiziellem Update
            os.environ["JARVIS_KERN_AUS"] = "1"
            assert kern.umleiten(V) is None
            del os.environ["JARVIS_KERN_AUS"]
            assert kern.umleiten("9.9.10") is None and not kern.ist_aktiv()
            assert "9.9.10" in kern.hinweis_abholen()
            kern.original(V)
            assert not kern.ist_aktiv() and kern.geaenderte_dateien() == []
            verlauf = (kern.basis() / "verlauf.txt").read_text(encoding="utf-8")
            assert "DIAGNOSE BESTANDEN" in verlauf and "WIEDERHERGESTELLT" in verlauf

            # Abbruch der KI wird sauber gemeldet
            ok, text = kern.umbauen(lambda n: json.dumps({"abbruch": "geht nicht ohne neue Hardware"}), V,
                                    "Mach Kaffee fuer mich")
            assert not ok and "Hardware" in text
            assert kern.syntax_pruefen(kern.quelle()) == []

            # Mac: Stand = Version + Commit aus mac_build.txt
            assert kern.stand("1.0", "20 abcdef1234567890") == "1.0+abcdef123456" and kern.stand("1.0", "") == "1.0"
            (kern.quelle() / kern.STAND_DATEI).write_text("21 abcdef1234567890\n", encoding="utf-8")
            assert kern.version_aus(kern.quelle()) == V + "+abcdef123456" and not kern.quellcode_vorhanden(V)
        finally:
            sys.meta_path[:] = alt_meta
            sys.modules.pop("rechner_kt", None)
            for k in ("JARVIS_KERN_BASIS", "JARVIS_KERN_AUS"):
                os.environ.pop(k, None)
            os.environ.update(alt_umgebung)
    return True


if __name__ == "__main__":
    print("BESTANDEN" if pruefen() else "FEHLER")
