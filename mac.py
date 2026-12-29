"""macOS-Gegenstuecke zu den Windows-Teilen von Jarvis.

Wird nur unter macOS benutzt (sys.platform == "darwin"). Die Windows-Wege bleiben unveraendert; an den passenden Stellen
steht jeweils ein frueher Abzweig `if sys.platform == "darwin": return mac.<funktion>(...)`.
Alles laeuft ohne Adminrechte und ohne Zusatzpakete ueber Bordmittel (open, osascript, say, afplay, pmset).
"""

import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

IST_MAC = sys.platform == "darwin"

# Werkzeuge, die es auf dem Mac (noch) nicht gibt - werden der KI gar nicht erst angeboten
NUR_WINDOWS_WERKZEUGE = {"fenster_auflisten", "fenster_steuern", "bedienelemente", "maus", "tastatur"}


def daten_basis():
    """Hierhin gehoeren App-Daten auf dem Mac (entspricht %LOCALAPPDATA% unter Windows)."""
    return Path.home() / "Library" / "Application Support"


def _osa(skript, timeout=15):
    r = subprocess.run(["osascript", "-e", skript], capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


# ================================================================ Programme und Dateien

PROGRAMM_ORDNER = ["/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
                   str(Path.home() / "Applications")]
ALIASE = {
    "rechner": "Calculator", "taschenrechner": "Calculator", "editor": "TextEdit", "notepad": "TextEdit",
    "textedit": "TextEdit", "explorer": "Finder", "datei explorer": "Finder", "dateien": "Finder", "finder": "Finder",
    "einstellungen": "System Settings", "systemeinstellungen": "System Settings", "terminal": "Terminal",
    "task manager": "Activity Monitor", "taskmanager": "Activity Monitor", "aktivitaetsanzeige": "Activity Monitor",
    "kalender": "Calendar", "musik": "Music", "notizen": "Notes", "erinnerungen": "Reminders", "fotos": "Photos",
    "nachrichten": "Messages", "vorschau": "Preview", "karten": "Maps", "kontakte": "Contacts",
    "app store": "App Store", "bildschirmfoto": "Screenshot",
}


def programme_auflisten():
    """Alle .app-Programme aus den ueblichen Ordnern (eine Ebene Unterordner, z. B. /Applications/Adobe .../)."""
    liste, bekannt = [], set()
    for ordner in PROGRAMM_ORDNER:
        o = Path(ordner)
        if not o.is_dir():
            continue
        kandidaten = list(o.glob("*.app")) + list(o.glob("*/*.app"))
        for app in sorted(kandidaten):
            if app.stem.lower() not in bekannt:
                bekannt.add(app.stem.lower())
                liste.append({"name": app.stem, "start": str(app), "art": "app"})
    return liste


def programm_starten(ziel):
    """ziel: Pfad zu einer .app oder ein App-Name. True, wenn macOS das Programm starten konnte."""
    r = subprocess.run(["open", "-a", str(ziel)], capture_output=True, text=True, timeout=30)
    return r.returncode == 0


def alias(name):
    return ALIASE.get(name)


def oeffnen(ziel):
    r = subprocess.run(["open", str(ziel)], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "").strip() or "macOS konnte das nicht oeffnen.")


# ================================================================ Lautstaerke, Energie, Helligkeit

def lautstaerke(aktion, wert=None):
    code, jetzt, _ = _osa("output volume of (get volume settings)")
    try:
        jetzt = int(jetzt)
    except ValueError:
        jetzt = 50
    if aktion == "stumm":
        _osa("set volume output muted true")
        return "Ton aus."
    if aktion == "ton_an":
        _osa("set volume output muted false")
        return f"Ton an, Lautstaerke {jetzt} Prozent."
    neu = int(wert) if aktion == "lautstaerke" else jetzt + (int(wert or 10) if aktion == "lauter" else -int(wert or 10))
    neu = max(0, min(100, neu))
    code, _, fehler = _osa(f"set volume output volume {neu} without output muted")
    if code != 0:
        return f"Die Lautstaerke liess sich nicht aendern ({fehler or code})."
    return f"Lautstaerke {neu} Prozent."


def helligkeit(wert=None, aktion="setzen"):
    return ("Die Bildschirmhelligkeit kann ich auf dem Mac noch nicht einstellen. "
            "Das geht ueber die Helligkeitstasten oder das Kontrollzentrum.")


_GEPLANT = {"timer": None}


def energie(aktion):
    """sperren, ruhezustand, herunterfahren, neustarten, abbrechen, abmelden - wie unter Windows."""
    if aktion == "sperren":
        # Bildschirm aus = gesperrt, wenn in den Einstellungen 'Passwort nach Ruhezustand sofort' gilt (Standard)
        subprocess.run(["pmset", "displaysleepnow"], capture_output=True)
        return "Bildschirm gesperrt."
    if aktion == "ruhezustand":
        threading.Timer(3.0, lambda: subprocess.run(["pmset", "sleepnow"], capture_output=True)).start()
        return "Ich schicke den Mac in drei Sekunden in den Ruhezustand."
    if aktion in ("herunterfahren", "neustarten"):
        befehl = "shut down" if aktion == "herunterfahren" else "restart"
        if _GEPLANT["timer"]:
            _GEPLANT["timer"].cancel()
        t = threading.Timer(60.0, lambda: _osa(f'tell application "System Events" to {befehl}', timeout=30))
        t.daemon = True
        t.start()
        _GEPLANT["timer"] = t
        wort = "faehrt in 60 Sekunden herunter" if aktion == "herunterfahren" else "startet in 60 Sekunden neu"
        return f"Der Mac {wort}. Sag 'Abbrechen', wenn nicht."
    if aktion == "abbrechen":
        if _GEPLANT["timer"]:
            _GEPLANT["timer"].cancel()
            _GEPLANT["timer"] = None
            return "Abgebrochen."
        return "Es war nichts geplant."
    if aktion == "abmelden":
        threading.Timer(2.0, lambda: _osa('tell application "System Events" to log out', timeout=30)).start()
        return "Ich melde dich ab."
    return f"Die Aktion {aktion} kenne ich nicht."


# ================================================================ Befehle und Papierkorb

VERBOTEN = re.compile(r"\bsudo\b|\bsu\s|rm\s+-[a-z]*r[a-z]*f?\s+/(\s|$)|diskutil\s+(erase|partition|zero)|csrutil|"
                      r"\bdd\s+if=|mkfs|nvram|spctl\s+--master-disable|launchctl\s+.*system/", re.I)


def befehl_ausfuehren(befehl, ordner=None, zeitlimit=90):
    """Terminal-Befehl (zsh) als normaler Nutzer. Gibt Ausgabe (gekuerzt) zurueck."""
    if VERBOTEN.search(befehl or ""):
        return "Diesen Befehl fuehre ich nicht aus (Adminrechte oder systemkritisch)."
    try:
        r = subprocess.run(["/bin/zsh", "-lc", befehl], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=zeitlimit, cwd=str(Path(ordner).expanduser()) if ordner else str(Path.home()),
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return f"Der Befehl lief laenger als {zeitlimit} Sekunden und wurde abgebrochen."
    ausgabe = ((r.stdout or "") + ("\nFEHLER:\n" + r.stderr if (r.stderr or "").strip() else "")).strip() or "(keine Ausgabe)"
    if len(ausgabe) > 6000:
        ausgabe = ausgabe[:6000] + "\n[... gekuerzt]"
    return f"Exitcode {r.returncode}\n{ausgabe}"


def in_papierkorb(pfad):
    """In den Papierkorb (wiederherstellbar). Erst ueber den Finder ('Zuruecklegen' moeglich), sonst nach ~/.Trash."""
    p = Path(pfad).expanduser().resolve()
    sicher = str(p).replace("\\", "\\\\").replace('"', '\\"')
    if not os.environ.get("CI"):          # auf Testrechnern ohne Bildschirm-Nutzer wuerde der Finder nachfragen
        try:
            code, _, _ = _osa(f'tell application "Finder" to delete (POSIX file "{sicher}")', timeout=30)
            if code == 0 and not p.exists():
                return
        except Exception:
            pass
    import shutil

    papierkorb = Path.home() / ".Trash"
    ziel = papierkorb / p.name
    if ziel.exists():
        ziel = papierkorb / f"{p.stem} {time.strftime('%H-%M-%S')}{p.suffix}"
    shutil.move(str(p), str(ziel))


# ================================================================ Ton und Ersatzstimme

def ton_abspielen(pfad, stopp=None, beim_start=None):
    """Spielt eine Audiodatei mit afplay (Ersatzweg, wenn PyAudio nicht geht). stopp: threading.Event."""
    laenge = 0
    try:
        import miniaudio

        laenge = int(miniaudio.get_file_info(str(pfad)).duration * 1000)
    except Exception:
        pass
    p = subprocess.Popen(["afplay", str(pfad)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if beim_start:
        try:
            beim_start(laenge)
        except Exception:
            pass
    while p.poll() is None:
        if stopp is not None and stopp.is_set():
            p.terminate()
            break
        time.sleep(0.04)


def piepen(toene):
    """Ersatz fuer winsound.Beep: kurzer Systemton je Ton."""
    for _hz, ms in toene:
        subprocess.run(["afplay", "-t", f"{max(0.05, ms / 1000):.2f}", "/System/Library/Sounds/Tink.aiff"],
                       capture_output=True)


def ersatzstimme(text, stopp=None, tempo=180):
    """Ohne Internet: macOS spricht selbst (Standardstimme der Systemeinstellungen)."""
    p = subprocess.Popen(["say", "-r", str(int(tempo)), text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while p.poll() is None:
        if stopp is not None and stopp.is_set():
            p.terminate()
            break
        time.sleep(0.05)


# ================================================================ macOS-Stimmen (say)

PRAEFIX = "mac:"
_STIMMEN_CACHE = {"zeit": 0, "liste": []}


def stimmen_lesen(ausgabe):
    """Zeilen von `say -v '?'` -> [{'name', 'sprache'}]. Format: 'Anna (Premium)    de_DE    # Hallo! ...'"""
    liste = []
    for zeile in (ausgabe or "").splitlines():
        m = re.match(r"^(.+?)\s+([a-z]{2}[_-][A-Z]{2})\s+#", zeile)
        if m:
            liste.append({"name": m.group(1).strip(), "sprache": m.group(2).replace("-", "_")})
    return liste


def stimmen(sprache="de"):
    """Installierte macOS-Stimmen fuer eine Sprache (Premium/Erweitert zuerst)."""
    if not IST_MAC:
        return []
    if time.time() - _STIMMEN_CACHE["zeit"] > 300:
        try:
            r = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=15)
            _STIMMEN_CACHE.update(zeit=time.time(), liste=stimmen_lesen(r.stdout))
        except Exception:
            _STIMMEN_CACHE.update(zeit=time.time(), liste=[])
    passend = [s["name"] for s in _STIMMEN_CACHE["liste"] if s["sprache"].startswith(sprache)]
    rang = lambda n: (0 if "Premium" in n else 1 if ("Erweitert" in n or "Enhanced" in n) else 2, n)
    return sorted(passend, key=rang)


SYSTEMSTIMME = "System"  # mac:System = `say` ohne -v -> die in macOS eingestellte Systemstimme (auch Siri-Stimmen)


def ist_mac_stimme(stimme):
    return str(stimme or "").startswith(PRAEFIX)


def tempo_aus(stimmtempo, basis=185):
    """'+5%' -> Woerter pro Minute fuer say."""
    m = re.fullmatch(r"\s*([+-]?\d+)\s*%\s*", str(stimmtempo or "+0%"))
    prozent = int(m.group(1)) if m else 0
    return max(90, min(400, round(basis * (1 + prozent / 100))))


def say_teil(text, stimme, stimmtempo="+0%"):
    """Ein Satzteil mit einer macOS-Stimme -> (wav-Pfad, []) - gleiches Format wie stimme.edge_teil."""
    name = stimme[len(PRAEFIX):] if ist_mac_stimme(stimme) else stimme
    pfad = os.path.join(tempfile.gettempdir(), f"jarvis_say_{uuid.uuid4().hex}.wav")
    stimmwahl = [] if name == SYSTEMSTIMME else ["-v", name]   # Siri-Stimmen gibt macOS nur als Systemstimme heraus
    r = subprocess.run(["say", *stimmwahl, "-r", str(tempo_aus(stimmtempo)), "--file-format=WAVE",
                        "--data-format=LEI16@24000", "-o", pfad, "--", text], capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not os.path.exists(pfad) or os.path.getsize(pfad) < 100:
        anzeige = "Systemstimme" if name == SYSTEMSTIMME else name
        raise RuntimeError(f"macOS-Stimme '{anzeige}' geht nicht: {(r.stderr or '').strip() or r.returncode}")
    return pfad, []


# ================================================================ Schluesselbund (statt DPAPI)

DIENST = "Jarvis"


def schluesselbund_speichern(text):
    """Legt ein Geheimnis im macOS-Schluesselbund ab und gibt die Kennung zurueck (oder None)."""
    try:
        import keyring

        kennung = uuid.uuid4().hex
        keyring.set_password(DIENST, kennung, text)
        return kennung
    except Exception:
        return None


def schluesselbund_lesen(kennung):
    import keyring

    wert = keyring.get_password(DIENST, kennung)
    if wert is None:
        raise KeyError("Eintrag im Schluesselbund fehlt.")
    return wert
