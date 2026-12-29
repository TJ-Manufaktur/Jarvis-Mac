"""Tests fuer mac.py. Teile ohne macOS laufen ueberall, der Rest nur auf einem Mac (GitHub: Mac-Test)."""

import os
import sys
import tempfile
from pathlib import Path

import mac


def pruefen():
    # say -v '?' auslesen
    beispiel = ("Anna                de_DE    # Hallo! Ich heisse Anna.\n"
                "Anna (Premium)      de_DE    # Hallo! Ich heisse Anna.\n"
                "Eddy (Deutsch (Deutschland)) de_DE    # Hallo! Ich heisse Eddy.\n"
                "Albert              en_US    # Hello! My name is Albert.\n"
                "kaputte Zeile\n")
    liste = mac.stimmen_lesen(beispiel)
    assert [s["name"] for s in liste] == ["Anna", "Anna (Premium)", "Eddy (Deutsch (Deutschland))", "Albert"], liste
    assert liste[0]["sprache"] == "de_DE" and liste[3]["sprache"] == "en_US"
    assert mac.tempo_aus("+0%") == 185 and mac.tempo_aus("+10%") == 204 and mac.tempo_aus("quatsch") == 185
    assert mac.ist_mac_stimme("mac:Anna") and not mac.ist_mac_stimme("de-DE-FlorianMultilingualNeural")
    # Sperrliste fuer Terminal-Befehle (nur das Muster pruefen, nichts ausfuehren)
    for gesperrt in ("sudo ls", "diskutil eraseDisk JHFS+ X disk9", "csrutil disable", "spctl --master-disable"):
        assert mac.VERBOTEN.search(gesperrt), gesperrt
    for erlaubt in ("ls -la ~/Downloads", "echo hallo", "open -a Safari"):
        assert not mac.VERBOTEN.search(erlaubt), erlaubt
    assert mac.NUR_WINDOWS_WERKZEUGE >= {"maus", "tastatur", "fenster_steuern"}
    import selbstausbau

    assert "{{" not in selbstausbau.ANLEITUNG
    assert ("macOS" in selbstausbau.ANLEITUNG) == (sys.platform == "darwin")
    assert mac.SYSTEMSTIMME == "System"
    if sys.platform != "darwin":
        return True
    # ---- ab hier nur auf dem Mac
    assert str(mac.daten_basis()).endswith("Library/Application Support")
    namen = {p["name"] for p in mac.programme_auflisten()}
    assert ({"Calculator", "TextEdit"} & namen) or ({"Rechner"} & namen), sorted(namen)[:20]
    assert mac.befehl_ausfuehren("echo hallo").endswith("hallo")
    assert "Exitcode 3" in mac.befehl_ausfuehren("exit 3")
    stimmen = mac.stimmen("de") or mac.stimmen("en")
    print("macOS-Stimmen:", stimmen[:8])
    stimme = "mac:" + (stimmen[0] if stimmen else "Samantha")
    wav, _ = mac.say_teil("Guten Abend. Das ist ein Test.", stimme)
    try:
        import miniaudio

        info = miniaudio.get_file_info(wav)
        assert info.sample_rate == 24000 and info.nchannels == 1 and info.duration > 0.5, (info.sample_rate, info.duration)
    finally:
        os.remove(wav)
    wav, _ = mac.say_teil("Systemstimme.", "mac:" + mac.SYSTEMSTIMME)   # ohne -v: die in macOS eingestellte Stimme
    assert os.path.getsize(wav) > 1000
    os.remove(wav)
    # Papierkorb: eine eigene Testdatei verschwindet am alten Ort
    with tempfile.TemporaryDirectory() as ordner:
        datei = Path(ordner) / "jarvis_papierkorb_test.txt"
        datei.write_text("weg")
        mac.in_papierkorb(datei)
        assert not datei.exists()
    # Schluesselbund (auf dem GitHub-Mac evtl. gesperrt -> dann nur melden)
    kennung = None if os.environ.get("CI") else mac.schluesselbund_speichern("geheim-123")
    if kennung:
        assert mac.schluesselbund_lesen(kennung) == "geheim-123"
    else:
        print("Hinweis: Schluesselbund nicht verfuegbar (Testrechner) - Rueckfall auf b64")
    return True


if __name__ == "__main__":
    print("Mac-Test BESTANDEN" if pruefen() else "FEHLER")
