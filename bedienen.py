"""PC bedienen wie der Nutzer: Fenster anordnen, Maus, Tastatur, Bedienelemente (Windows-Bedienungshilfe/UIA),
Befehle (PowerShell, ohne Adminrechte) und Dateien. Nur Windows; alles ohne Adminrechte.

Notbremse: Maus in die obere linke Bildschirmecke schieben, Esc im Jarvis-Fenster oder "Stopp" -> BEDIEN_STOPP.
"""

import ctypes
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

BEDIEN_STOPP = threading.Event()
KEIN_FENSTER = 0x08000000 if sys.platform == "win32" else 0
LETZTER_SCREENSHOT = {"bild_b": 0, "bild_h": 0, "x0": 0, "y0": 0, "b": 0, "h": 0}
_LETZTE_ELEMENTE = {"liste": [], "fenster": None}


class Abgebrochen(Exception):
    pass


def _win():
    if sys.platform != "win32":
        raise RuntimeError("Das geht nur unter Windows.")
    return ctypes.windll.user32


def notbremse_pruefen():
    """Maus in der oberen linken Ecke oder Stopp gedrueckt -> sofort abbrechen."""
    if BEDIEN_STOPP.is_set():
        raise Abgebrochen("Abgebrochen (Stopp).")
    if sys.platform == "win32":
        p = _punkt()
        x0, y0 = _virtuell()[:2]
        if p[0] <= x0 + 2 and p[1] <= y0 + 2:
            BEDIEN_STOPP.set()
            raise Abgebrochen("Abgebrochen (Maus in der Ecke = Notbremse).")


# ================================================================ Bildschirm-Geometrie

def _virtuell():
    u = _win()
    return u.GetSystemMetrics(76), u.GetSystemMetrics(77), u.GetSystemMetrics(78), u.GetSystemMetrics(79)


def screenshot_merken(bild_b, bild_h):
    """Von screenshot_base64 aufgerufen: damit Bild-Koordinaten in Bildschirm-Koordinaten umgerechnet werden koennen."""
    try:
        x0, y0, b, h = _virtuell()
    except Exception:
        x0, y0, b, h = 0, 0, bild_b, bild_h
    LETZTER_SCREENSHOT.update(bild_b=bild_b, bild_h=bild_h, x0=x0, y0=y0, b=b, h=h)


def bild_zu_bildschirm(x, y):
    s = LETZTER_SCREENSHOT
    if not s["bild_b"]:
        return int(x), int(y)
    return int(s["x0"] + x * s["b"] / s["bild_b"]), int(s["y0"] + y * s["h"] / s["bild_h"])


def monitore():
    """Liste der Monitore mit Arbeitsbereich (ohne Taskleiste): [{nr, x, y, b, h, haupt}]"""
    from ctypes import wintypes

    u = _win()
    ergebnis = []

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def sammeln(hmon, _hdc, _rect, _):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        u.GetMonitorInfoW(hmon, ctypes.byref(info))
        w = info.rcWork
        ergebnis.append({"x": w.left, "y": w.top, "b": w.right - w.left, "h": w.bottom - w.top, "haupt": bool(info.dwFlags & 1)})
        return True

    u.EnumDisplayMonitors(None, None, sammeln, 0)
    ergebnis.sort(key=lambda m: (not m["haupt"], m["x"], m["y"]))   # Hauptmonitor = 1, dann von links nach rechts
    for i, m in enumerate(ergebnis, 1):
        m["nr"] = i
    return ergebnis


# ================================================================ Fenster anordnen

def _rechteck(hwnd):
    from ctypes import wintypes

    r = wintypes.RECT()
    _win().GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def _monitor_von(hwnd, liste):
    x, y, b, h = _rechteck(hwnd)
    mx, my = x + b // 2, y + h // 2
    for m in liste:
        if m["x"] <= mx < m["x"] + m["b"] and m["y"] <= my < m["y"] + m["h"]:
            return m
    return liste[0]


def fenster_anordnen(hwnd, aktion, x=None, y=None, breite=None, hoehe=None, monitor=None):
    """aktion: verschieben, groesse, links, rechts, oben, unten, mitte, monitor, vollflaeche, ecke_oben_links, ..."""
    u = _win()
    mons = monitore()
    ziel = _monitor_von(hwnd, mons)
    if monitor:
        try:
            ziel = mons[int(monitor) - 1]
        except (ValueError, IndexError):
            return f"Monitor {monitor} gibt es nicht (vorhanden: {len(mons)})."
    u.ShowWindow(hwnd, 9)                       # erst wiederherstellen (aus maximiert/minimiert)
    ax, ay, ab, ah = _rechteck(hwnd)
    mx, my, mb, mh = ziel["x"], ziel["y"], ziel["b"], ziel["h"]
    halb_b, halb_h = mb // 2, mh // 2
    neu = {
        "links": (mx, my, halb_b, mh), "rechts": (mx + halb_b, my, mb - halb_b, mh),
        "oben": (mx, my, mb, halb_h), "unten": (mx, my + halb_h, mb, mh - halb_h),
        "oben_links": (mx, my, halb_b, halb_h), "oben_rechts": (mx + halb_b, my, mb - halb_b, halb_h),
        "unten_links": (mx, my + halb_h, halb_b, mh - halb_h), "unten_rechts": (mx + halb_b, my + halb_h, mb - halb_b, mh - halb_h),
        "vollflaeche": (mx, my, mb, mh),
    }.get(aktion)
    if aktion == "mitte":
        b, h = min(ab, mb), min(ah, mh)
        neu = (mx + (mb - b) // 2, my + (mh - h) // 2, b, h)
    elif aktion == "monitor":
        # gleiche relative Lage auf dem Zielmonitor
        quelle = _monitor_von(hwnd, mons)
        rx, ry = (ax - quelle["x"]) / max(1, quelle["b"]), (ay - quelle["y"]) / max(1, quelle["h"])
        b, h = min(ab, mb), min(ah, mh)
        neu = (int(mx + rx * mb), int(my + ry * mh), b, h)
        neu = (min(neu[0], mx + mb - b), min(neu[1], my + mh - h), b, h)
    elif aktion == "verschieben":
        if x is None or y is None:
            return "Fuer 'verschieben' bitte x und y angeben (Bildschirm-Pixel der linken oberen Ecke)."
        neu = (int(x), int(y), ab, ah)
    elif aktion == "groesse":
        if not breite or not hoehe:
            return "Fuer 'groesse' bitte breite und hoehe angeben."
        neu = (ax, ay, int(breite), int(hoehe))
    if not neu:
        return f"Die Anordnung '{aktion}' kenne ich nicht."
    u.SetWindowPos(hwnd, 0, int(neu[0]), int(neu[1]), int(neu[2]), int(neu[3]), 0x0004 | 0x0040)  # NOZORDER|SHOWWINDOW
    return f"Fenster {aktion}: Position {neu[0]},{neu[1]}, Groesse {neu[2]}x{neu[3]} (Monitor {ziel['nr']})."


# ================================================================ Maus und Tastatur (SendInput)

_STRUKTUREN = []


def _strukturen():
    """Die ctypes-Strukturen nur einmal anlegen - sonst passen die Typen bei SendInput nicht zusammen."""
    if _STRUKTUREN:
        return _STRUKTUREN[0]
    from ctypes import wintypes

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG))]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG))]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    _STRUKTUREN.append((INPUT, MOUSEINPUT, KEYBDINPUT))
    return _STRUKTUREN[0]


def _senden(*eingaben):
    INPUT = _strukturen()[0]
    feld = (INPUT * len(eingaben))(*eingaben)
    _win().SendInput(len(eingaben), feld, ctypes.sizeof(INPUT))


def _maus_eingabe(flags, daten=0):
    INPUT, MOUSEINPUT, _ = _strukturen()
    e = INPUT()
    e.type = 0
    e.u.mi = MOUSEINPUT(0, 0, daten & 0xFFFFFFFF, flags, 0, None)
    return e


def _taste_eingabe(vk=0, scan=0, flags=0):
    INPUT, _, KEYBDINPUT = _strukturen()
    e = INPUT()
    e.type = 1
    e.u.ki = KEYBDINPUT(vk, scan, flags, 0, None)
    return e


def _punkt():
    from ctypes import wintypes

    p = wintypes.POINT()
    _win().GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def maus(aktion, x=None, y=None, bis_x=None, bis_y=None, menge=None, bildkoordinaten=True):
    """aktion: klicken, doppelklick, rechtsklick, mittelklick, bewegen, ziehen, scrollen.
    x/y: Koordinaten im zuletzt gesehenen Screenshot (bildkoordinaten=True) oder Bildschirm-Pixel."""
    u = _win()
    notbremse_pruefen()
    if x is not None and y is not None:
        sx, sy = bild_zu_bildschirm(x, y) if bildkoordinaten else (int(x), int(y))
        u.SetCursorPos(sx, sy)
        time.sleep(0.05)
    else:
        sx, sy = _punkt()
    import freigabe

    if freigabe.eigenes_fenster(sx, sy) or (bis_x is not None and bis_y is not None and freigabe.eigenes_fenster(
            *(bild_zu_bildschirm(bis_x, bis_y) if bildkoordinaten else (int(bis_x), int(bis_y))))):
        return "Fenster von Jarvis selbst bediene ich nicht per Maus (Schutz der Einstellungen)."
    LINKS_AB, LINKS_AUF, RECHTS_AB, RECHTS_AUF, MITTE_AB, MITTE_AUF, RAD = 0x2, 0x4, 0x8, 0x10, 0x20, 0x40, 0x800
    if aktion == "klicken":
        _senden(_maus_eingabe(LINKS_AB), _maus_eingabe(LINKS_AUF))
    elif aktion == "doppelklick":
        _senden(_maus_eingabe(LINKS_AB), _maus_eingabe(LINKS_AUF))
        time.sleep(0.06)
        _senden(_maus_eingabe(LINKS_AB), _maus_eingabe(LINKS_AUF))
    elif aktion == "rechtsklick":
        _senden(_maus_eingabe(RECHTS_AB), _maus_eingabe(RECHTS_AUF))
    elif aktion == "mittelklick":
        _senden(_maus_eingabe(MITTE_AB), _maus_eingabe(MITTE_AUF))
    elif aktion == "scrollen":
        schritte = int(menge or -3)              # negativ = nach unten
        _senden(_maus_eingabe(RAD, 120 * schritte))
    elif aktion == "ziehen":
        if bis_x is None or bis_y is None:
            return "Fuer 'ziehen' bitte bis_x und bis_y angeben."
        zx, zy = bild_zu_bildschirm(bis_x, bis_y) if bildkoordinaten else (int(bis_x), int(bis_y))
        _senden(_maus_eingabe(LINKS_AB))
        for i in range(1, 21):                   # sanft ziehen, damit Programme es als Ziehen erkennen
            u.SetCursorPos(int(sx + (zx - sx) * i / 20), int(sy + (zy - sy) * i / 20))
            time.sleep(0.015)
        _senden(_maus_eingabe(LINKS_AUF))
        return f"Gezogen von {sx},{sy} nach {zx},{zy}."
    elif aktion != "bewegen":
        return f"Die Mausaktion '{aktion}' kenne ich nicht."
    time.sleep(0.15)
    return f"Maus {aktion} bei {sx},{sy}."


VK = {
    "strg": 0x11, "ctrl": 0x11, "steuerung": 0x11, "alt": 0x12, "umschalt": 0x10, "shift": 0x10, "win": 0x5B, "windows": 0x5B,
    "altgr": 0xA5, "enter": 0x0D, "eingabe": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "leer": 0x20,
    "leertaste": 0x20, "space": 0x20, "ruecktaste": 0x08, "backspace": 0x08, "entf": 0x2E, "delete": 0x2E, "einfg": 0x2D,
    "pos1": 0x24, "home": 0x24, "ende": 0x23, "end": 0x23, "bildauf": 0x21, "pageup": 0x21, "bildab": 0x22, "pagedown": 0x22,
    "links": 0x25, "left": 0x25, "hoch": 0x26, "oben": 0x26, "up": 0x26, "rechts": 0x27, "right": 0x27, "runter": 0x28,
    "unten": 0x28, "down": 0x28, "druck": 0x2C, "menue": 0x5D, "lauter": 0xAF, "leiser": 0xAE, "stumm": 0xAD,
    "play": 0xB3, "naechster": 0xB0, "vorheriger": 0xB1,
}
VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})
ERWEITERT = {0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x5B, 0x5D, 0xA5}


def _vk(name):
    n = name.strip().lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    if n in VK:
        return VK[n]
    if len(n) == 1 and (n.isalnum()):
        return ord(n.upper())
    raise ValueError(f"Taste '{name}' kenne ich nicht.")


def tasten(kombination):
    """z. B. 'strg+c', 'alt+tab', 'win+e', 'enter', 'strg+umschalt+esc'. Mehrere nacheinander mit Leerzeichen: 'tab tab enter'."""
    notbremse_pruefen()
    for kombi in kombination.split():
        teile = [_vk(t) for t in kombi.split("+") if t]
        runter = [_taste_eingabe(vk, 0, 1 if vk in ERWEITERT else 0) for vk in teile]
        hoch = [_taste_eingabe(vk, 0, (1 if vk in ERWEITERT else 0) | 2) for vk in reversed(teile)]
        _senden(*(runter + hoch))
        time.sleep(0.08)
    return f"Tasten gedrueckt: {kombination}"


def tippen(text):
    """Tippt beliebigen Text (auch Umlaute, Sonderzeichen) wie von Hand."""
    notbremse_pruefen()
    for i, zeichen in enumerate(text):
        if i % 40 == 0:
            notbremse_pruefen()
        if zeichen == "\n":
            _senden(_taste_eingabe(0x0D), _taste_eingabe(0x0D, 0, 2))
            continue
        code = ord(zeichen)
        einheiten = [code] if code < 0x10000 else [0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF)]
        for e in einheiten:
            _senden(_taste_eingabe(0, e, 4), _taste_eingabe(0, e, 4 | 2))      # KEYEVENTF_UNICODE
        time.sleep(0.004)
    return f"Getippt: {len(text)} Zeichen."


# ================================================================ Bedienelemente (Windows-Bedienungshilfe / UIA)

STEUER_TYPEN = {"ButtonControl": "Knopf", "EditControl": "Eingabefeld", "MenuItemControl": "Menuepunkt",
                "ListItemControl": "Listeneintrag", "HyperlinkControl": "Link", "TabItemControl": "Reiter",
                "CheckBoxControl": "Haekchen", "RadioButtonControl": "Optionsfeld", "ComboBoxControl": "Auswahlliste",
                "TreeItemControl": "Baumeintrag", "SplitButtonControl": "Knopf", "DocumentControl": "Dokument",
                "MenuBarControl": None, "SliderControl": "Regler", "DataItemControl": "Tabelleneintrag",
                "TextControl": "Text"}


def _uia():
    try:
        import uiautomation as auto
    except ImportError:
        raise RuntimeError("Die Windows-Bedienungshilfe (Paket 'uiautomation') ist nicht installiert.")
    return auto


def elemente_auflisten(fenster_hwnd=None, max_anzahl=120, mit_text=False):
    """Nummerierte Liste der bedienbaren Elemente im Fenster (Name, Art, Position)."""
    auto = _uia()
    with auto.UIAutomationInitializerInThread():
        wurzel = auto.ControlFromHandle(fenster_hwnd) if fenster_hwnd else auto.GetForegroundControl()
        if wurzel is None:
            return "Kein Fenster gefunden."
        titel = wurzel.Name
        liste = []
        for ctrl, tiefe in auto.WalkControl(wurzel, includeTop=False, maxDepth=25):
            if len(liste) >= max_anzahl:
                break
            art = STEUER_TYPEN.get(ctrl.ControlTypeName)
            if not art or (art == "Text" and not mit_text):
                continue
            try:
                r = ctrl.BoundingRectangle
                if r.width() <= 1 or r.height() <= 1 or ctrl.IsOffscreen:
                    continue
                name = (ctrl.Name or "").strip()
                wert = ""
                if art in ("Eingabefeld", "Auswahlliste", "Dokument"):
                    try:
                        wert = (ctrl.GetValuePattern().Value or "")[:80]
                    except Exception:
                        wert = ""
                if not name and not wert and art not in ("Eingabefeld",):
                    continue
                liste.append({"nr": len(liste) + 1, "art": art, "name": name[:80], "wert": wert,
                              "x": (r.left + r.right) // 2, "y": (r.top + r.bottom) // 2,
                              "rid": ctrl.GetRuntimeId() if hasattr(ctrl, "GetRuntimeId") else None})
            except Exception:
                continue
        _LETZTE_ELEMENTE.update(liste=liste, fenster=fenster_hwnd or wurzel.NativeWindowHandle)
    if not liste:
        return f"In '{titel}' habe ich keine bedienbaren Elemente gefunden. Dann hilft bildschirm_ansehen und maus."
    zeilen = [f"[{e['nr']}] {e['art']}: {e['name'] or '(ohne Namen)'}" + (f" = '{e['wert']}'" if e["wert"] else "") for e in liste]
    return f"Fenster '{titel}' - bedienbare Elemente:\n" + "\n".join(zeilen)


def _element_finden(nr=None, name=None):
    liste = _LETZTE_ELEMENTE["liste"]
    if not liste:
        raise RuntimeError("Bitte zuerst bedienelemente mit aktion 'auflisten' aufrufen.")
    if nr:
        for e in liste:
            if e["nr"] == int(nr):
                return e
        raise RuntimeError(f"Element Nummer {nr} gibt es nicht.")
    n = (name or "").lower().strip()
    treffer = [e for e in liste if e["name"].lower() == n] or [e for e in liste if n and n in e["name"].lower()]
    if not treffer:
        raise RuntimeError(f"Kein Element '{name}' gefunden. Liste neu abrufen oder Nummer angeben.")
    return treffer[0]


def element_bedienen(aktion, nr=None, name=None, text=None):
    """aktion: klicken, doppelklick, rechtsklick, eingeben (Text ins Feld, ersetzt Inhalt), lesen."""
    notbremse_pruefen()
    e = _element_finden(nr, name)
    if aktion in ("klicken", "doppelklick", "rechtsklick"):
        _win().SetCursorPos(e["x"], e["y"])
        time.sleep(0.05)
        maus(aktion, bildkoordinaten=False)
        return f"{e['art']} '{e['name']}' {aktion}."
    if aktion == "eingeben":
        _win().SetCursorPos(e["x"], e["y"])
        maus("klicken", bildkoordinaten=False)
        time.sleep(0.1)
        tasten("strg+a")
        tippen(text or "")
        return f"In '{e['name'] or e['art']}' eingegeben."
    if aktion == "lesen":
        return f"{e['art']} '{e['name']}': {e['wert'] or '(kein Wert)'}"
    return f"Die Aktion '{aktion}' kenne ich nicht."


# ================================================================ Befehle und Dateien

VERBOTEN = re.compile(r"-verb\s+runas|\brunas\b|start-process[^|;]*-verb|format-volume|\bformat\s+[a-z]:|bcdedit|diskpart|"
                      r"reg\s+delete\s+hklm|clear-disk|initialize-disk", re.I)


def befehl_ausfuehren(befehl, ordner=None, zeitlimit=90):
    """PowerShell-Befehl als normaler Nutzer (ohne Adminrechte). Gibt Ausgabe (gekuerzt) zurueck."""
    if sys.platform == "darwin":
        import mac

        return mac.befehl_ausfuehren(befehl, ordner, zeitlimit)
    if VERBOTEN.search(befehl or ""):
        return "Diesen Befehl fuehre ich nicht aus (Adminrechte oder systemkritisch)."
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", befehl], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=zeitlimit, creationflags=KEIN_FENSTER,
                           cwd=str(Path(ordner).expanduser()) if ordner else str(Path.home()))
    except subprocess.TimeoutExpired:
        return f"Der Befehl lief laenger als {zeitlimit} Sekunden und wurde abgebrochen."
    ausgabe = ((r.stdout or "") + ("\nFEHLER:\n" + r.stderr if r.stderr.strip() else "")).strip() or "(keine Ausgabe)"
    if len(ausgabe) > 6000:
        ausgabe = ausgabe[:6000] + "\n[... gekuerzt]"
    return f"Exitcode {r.returncode}\n{ausgabe}"


def in_papierkorb(pfad):
    """Loescht in den Papierkorb (wiederherstellbar)."""
    if sys.platform == "darwin":
        import mac

        return mac.in_papierkorb(pfad)
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]

    op = SHFILEOPSTRUCTW(None, 3, str(Path(pfad).resolve()) + "\0\0", None, 0x0040 | 0x0010 | 0x0004 | 0x0400, False, None, None)
    ergebnis = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if ergebnis != 0:
        raise RuntimeError(f"Loeschen fehlgeschlagen (Code {ergebnis}).")


def dateien(aktion, pfad, ziel=None):
    """aktion: kopieren, verschieben, umbenennen, ordner_anlegen, loeschen (Papierkorb), info."""
    import shutil

    quelle = Path(pfad).expanduser()
    if aktion == "ordner_anlegen":
        quelle.mkdir(parents=True, exist_ok=True)
        return f"Ordner angelegt: {quelle}"
    if not quelle.exists():
        return f"Nicht gefunden: {quelle}"
    if aktion == "info":
        s = quelle.stat()
        art = "Ordner" if quelle.is_dir() else f"Datei, {s.st_size / 1024:.0f} KB"
        return f"{quelle}: {art}, geaendert {time.strftime('%d.%m.%Y %H:%M', time.localtime(s.st_mtime))}"
    if aktion == "loeschen":
        in_papierkorb(quelle)
        return f"In den Papierkorb verschoben: {quelle}"
    if not ziel:
        return "Bitte ein Ziel angeben."
    zielpfad = Path(ziel).expanduser()
    if aktion == "umbenennen" and not zielpfad.is_absolute():
        zielpfad = quelle.with_name(ziel)
    if zielpfad.is_dir() and aktion in ("kopieren", "verschieben"):
        zielpfad = zielpfad / quelle.name
    if aktion == "kopieren":
        (shutil.copytree if quelle.is_dir() else shutil.copy2)(quelle, zielpfad)
    elif aktion in ("verschieben", "umbenennen"):
        shutil.move(str(quelle), str(zielpfad))
    else:
        return f"Die Aktion '{aktion}' kenne ich nicht."
    return f"{aktion.capitalize()}: {quelle} -> {zielpfad}"


def ziel_existiert(aktion, pfad, ziel):
    """Fuer Rueckfragen: wuerde die Aktion etwas ueberschreiben?"""
    if aktion not in ("kopieren", "verschieben", "umbenennen") or not ziel:
        return False
    quelle, z = Path(pfad).expanduser(), Path(ziel).expanduser()
    if aktion == "umbenennen" and not z.is_absolute():
        z = quelle.with_name(ziel)
    if z.is_dir() and aktion != "umbenennen":
        z = z / quelle.name
    return z.exists()


def ist_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False
