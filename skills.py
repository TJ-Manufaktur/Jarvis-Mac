"""Selbst gebaute Skills: liegen lokal im Installationsordner unter Skills/<id>/ und werden nie nach GitHub hochgeladen.

Aufbau eines Skills (Skills/<id>/):
  skill.py    - NAME, BESCHREIBUNG, WERKZEUGE (Liste), ausfuehren(werkzeug, args, jarvis) -> str,
                optional selbsttest(jarvis)
  skill.json  - Infos (Titel, Auftrag, Version, Datum) - schreibt Jarvis
  daten/      - eigener Datenordner des Skills

Deaktivierte Skills stehen in der Einstellung "skills_aus" und werden der KI nicht angeboten.
"""

import importlib.util
import json
import re
import os
import shutil
import sys
import threading
import time
import traceback
from pathlib import Path

ID_MUSTER = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
NAME_MUSTER = re.compile(r"^[a-z][a-z0-9_]{2,50}$")
_LOCK = threading.RLock()
_GELADEN = {}          # id -> {"id", "modul", "werkzeuge", "info", "fehler", "ordner"}
_WERKZEUG_ZU_SKILL = {}
_AUS = set()
_KERN_NAMEN = set()


class SkillFehler(Exception):
    pass


def skills_ordner():
    """Installationsordner\\Skills (bei der .exe neben Jarvis.exe, sonst neben dem Quellcode).
    Ist der Ordner nicht beschreibbar, landet er im Datenordner. JARVIS_SKILLS_ORDNER ueberschreibt (Tests)."""
    import os

    if os.environ.get("JARVIS_SKILLS_ORDNER"):
        ordner = Path(os.environ["JARVIS_SKILLS_ORDNER"])
        ordner.mkdir(parents=True, exist_ok=True)
        return ordner
    basis = (Path(sys.executable).parent if getattr(sys, "frozen", False)
             else Path(os.environ.get("JARVIS_ORIGINAL") or Path(__file__).resolve().parent))
    ordner = basis / "Skills"
    try:
        ordner.mkdir(parents=True, exist_ok=True)
        probe = ordner / ".schreibtest"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return ordner
    except OSError:
        ersatz = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Jarvis" / "Skills"
        ersatz.mkdir(parents=True, exist_ok=True)
        return ersatz


def entwurf_ordner():
    ordner = skills_ordner() / "_entwurf"
    ordner.mkdir(parents=True, exist_ok=True)
    return ordner


def id_aus_text(text):
    t = (text or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    t = re.sub(r"^[0-9_]+", "", t)[:40]
    return t if len(t) >= 3 else "skill_" + time.strftime("%Y%m%d%H%M%S")


# ---------------------------------------------------------------- Laden und Pruefen

def _modul_laden(ordner, sid):
    datei = Path(ordner) / "skill.py"
    if not datei.exists():
        raise SkillFehler("skill.py fehlt.")
    import freigabe

    grund = freigabe.skill_pruefen(datei.read_text(encoding="utf-8", errors="replace"))
    if grund:
        raise SkillFehler(grund)
    spec = importlib.util.spec_from_file_location(f"jarvis_skill_{sid}_{int(time.time() * 1000)}", datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def werkzeuge_pruefen(modul, sid, belegt=()):
    """Prueft die Werkzeug-Liste und gibt sie im OpenAI-Format zurueck."""
    roh = getattr(modul, "WERKZEUGE", None)
    if not isinstance(roh, list) or not roh:
        raise SkillFehler("WERKZEUGE muss eine nicht leere Liste sein.")
    if not callable(getattr(modul, "ausfuehren", None)):
        raise SkillFehler("Die Funktion ausfuehren(werkzeug, args, jarvis) fehlt.")
    ergebnis, namen = [], set()
    for w in roh:
        if isinstance(w, dict) and w.get("type") == "function":
            w = w.get("function", {})
        if not isinstance(w, dict):
            raise SkillFehler("Jedes Werkzeug muss ein dict sein.")
        name = str(w.get("name", ""))
        if not NAME_MUSTER.match(name):
            raise SkillFehler(f"Ungueltiger Werkzeugname '{name}' (nur a-z, 0-9, _; 3-50 Zeichen).")
        if name in namen or name in _KERN_NAMEN or name in belegt:
            raise SkillFehler(f"Der Werkzeugname '{name}' ist schon vergeben. Bitte einen eigenen, eindeutigen Namen waehlen.")
        namen.add(name)
        params = w.get("parameters") or {}
        if params.get("type") != "object" or not params.get("properties"):
            raise SkillFehler(f"Werkzeug '{name}': parameters braucht type 'object' und mindestens eine Eigenschaft.")
        beschreibung = str(w.get("description", "")).strip()
        if len(beschreibung) < 10:
            raise SkillFehler(f"Werkzeug '{name}': bitte eine aussagekraeftige description angeben.")
        ergebnis.append({"type": "function", "function": {
            "name": name, "description": f"[Skill {sid}] {beschreibung}"[:1000], "parameters": params}})
    json.dumps(ergebnis)
    return ergebnis


def info_lesen(ordner):
    try:
        return json.loads((Path(ordner) / "skill.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def info_schreiben(ordner, info):
    (Path(ordner) / "skill.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")


def neu_laden(kern_namen=None, aus=None):
    """Laedt alle Skills aus dem Skills-Ordner neu. Fehlerhafte Skills werden mit Fehlertext gefuehrt, aber nicht angeboten."""
    global _KERN_NAMEN, _AUS
    with _LOCK:
        if kern_namen is not None:
            _KERN_NAMEN = set(kern_namen)
        if aus is not None:
            _AUS = set(aus)
        _GELADEN.clear()
        _WERKZEUG_ZU_SKILL.clear()
        for ordner in sorted(skills_ordner().iterdir()) if skills_ordner().exists() else []:
            sid = ordner.name
            if not ordner.is_dir() or sid.startswith(("_", ".")) or not ID_MUSTER.match(sid):
                continue
            eintrag = {"id": sid, "ordner": ordner, "modul": None, "werkzeuge": [], "fehler": "", "info": info_lesen(ordner)}
            try:
                modul = _modul_laden(ordner, sid)
                eintrag["werkzeuge"] = werkzeuge_pruefen(modul, sid, belegt=_WERKZEUG_ZU_SKILL.keys())
                eintrag["modul"] = modul
                for w in eintrag["werkzeuge"]:
                    _WERKZEUG_ZU_SKILL[w["function"]["name"]] = sid
            except Exception as e:
                eintrag["fehler"] = f"{type(e).__name__}: {e}"[:400]
            _GELADEN[sid] = eintrag
        return liste()


def setze_aus(aus):
    global _AUS
    with _LOCK:
        _AUS = set(aus or [])


def liste():
    """[{id, titel, beschreibung, aktiv, fehler, werkzeuge, info}] fuer Menue und KI."""
    with _LOCK:
        ergebnis = []
        for sid, e in _GELADEN.items():
            modul = e["modul"]
            ergebnis.append({
                "id": sid,
                "titel": e["info"].get("titel") or getattr(modul, "NAME", None) or sid,
                "beschreibung": e["info"].get("beschreibung") or getattr(modul, "BESCHREIBUNG", "") or "",
                "aktiv": sid not in _AUS,
                "fehler": e["fehler"],
                "werkzeuge": [w["function"]["name"] for w in e["werkzeuge"]],
                "info": e["info"],
                "ordner": str(e["ordner"]),
            })
        return ergebnis


def werkzeuge():
    """Werkzeuge aller aktiven, fehlerfreien Skills (OpenAI-Format)."""
    with _LOCK:
        return [w for sid, e in _GELADEN.items() if sid not in _AUS and not e["fehler"] for w in e["werkzeuge"]]


def zustaendig(werkzeug_name):
    with _LOCK:
        sid = _WERKZEUG_ZU_SKILL.get(werkzeug_name)
        return sid if sid and sid not in _AUS else None


def ausfuehren(werkzeug_name, args, helfer_fabrik):
    """Fuehrt ein Skill-Werkzeug aus. helfer_fabrik(sid, ordner) liefert das jarvis-Objekt fuer den Skill."""
    sid = zustaendig(werkzeug_name)
    if not sid:
        return f"Der Skill fuer '{werkzeug_name}' ist ausgeschaltet oder nicht vorhanden."
    e = _GELADEN[sid]
    try:
        ergebnis = e["modul"].ausfuehren(werkzeug_name, args or {}, helfer_fabrik(sid, e["ordner"]))
    except Exception as fehler:
        traceback.print_exc()
        return f"Der Skill '{sid}' hatte einen Fehler: {type(fehler).__name__}: {fehler}"
    return str(ergebnis if ergebnis is not None else "Erledigt.")[:8000]


# ---------------------------------------------------------------- Vorladen beim Start

_GESTARTET = set()


def start_werkzeuge(sid):
    """Werkzeuge eines Skills, die ohne Angaben aufrufbar sind (fuer 'beim Start ausfuehren')."""
    with _LOCK:
        e = _GELADEN.get(sid)
        if not e:
            return []
        return [w["function"]["name"] for w in e["werkzeuge"]
                if not (w["function"].get("parameters") or {}).get("required")]


def hat_beim_start(sid):
    with _LOCK:
        e = _GELADEN.get(sid)
        return bool(e and e["modul"] is not None and callable(getattr(e["modul"], "beim_start", None)))


def starten(sid, helfer_fabrik, werkzeug=None):
    """Startet einen eingeschalteten Skill vor: beim_start(jarvis) aus dem Skill, sonst das gewaehlte Werkzeug ohne
    Angaben. Pro Sitzung nur einmal. Fehler legen Jarvis nie lahm. -> Text oder None (nichts zu tun)"""
    with _LOCK:
        e = _GELADEN.get(sid)
        if not e or e["fehler"] or sid in _AUS or sid in _GESTARTET or e["modul"] is None:
            return None
        funktion = getattr(e["modul"], "beim_start", None)
        if not callable(funktion) and werkzeug not in start_werkzeuge(sid):
            return None
        _GESTARTET.add(sid)
    try:
        if callable(funktion):
            ergebnis = funktion(helfer_fabrik(sid, e["ordner"]))
        else:
            ergebnis = e["modul"].ausfuehren(werkzeug, {}, helfer_fabrik(sid, e["ordner"]))
        return str(ergebnis if ergebnis is not None else "gestartet")[:500]
    except Exception as fehler:
        traceback.print_exc()
        return f"Start fehlgeschlagen: {type(fehler).__name__}: {fehler}"[:500]


def alle_starten(helfer_fabrik, autostart=None):
    """Alle eingeschalteten Skills vorladen: mit beim_start() immer, sonst das in autostart {sid: werkzeug} gewaehlte."""
    ergebnisse = {}
    for s in liste():
        if s["aktiv"] and not s["fehler"]:
            text = starten(s["id"], helfer_fabrik, (autostart or {}).get(s["id"]))
            if text is not None:
                ergebnisse[s["id"]] = text
    return ergebnisse


def gestartet_vergessen(sid=None):
    """Nach dem Ausschalten oder Aendern eines Skills darf er wieder gestartet werden."""
    with _LOCK:
        if sid is None:
            _GESTARTET.clear()
        else:
            _GESTARTET.discard(sid)


def finde(text):
    """Skill per id oder (Teil vom) Titel finden."""
    t = (text or "").lower().strip()
    eintraege = liste()
    for s in eintraege:
        if s["id"] == t or s["titel"].lower() == t:
            return s
    for s in eintraege:
        if t and (t in s["id"] or t in s["titel"].lower() or id_aus_text(t) in s["id"]):
            return s
    return None


def loeschen(sid):
    """Skill in den Papierkorb (Windows) bzw. nach Skills/_geloescht verschieben."""
    ordner = skills_ordner() / sid
    if not ordner.is_dir() or not ID_MUSTER.match(sid):
        raise SkillFehler(f"Skill '{sid}' nicht gefunden.")
    try:
        import bedienen

        bedienen.in_papierkorb(ordner)
    except Exception:
        ziel = skills_ordner() / "_geloescht" / f"{sid}_{time.strftime('%Y%m%d_%H%M%S')}"
        ziel.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(ordner), str(ziel))


# ---------------------------------------------------------------- Entwurf testen und uebernehmen

class TestHelfer:
    """Ersatz fuer das jarvis-Objekt im Test: fragt nichts, meldet nichts nach aussen."""

    def __init__(self, ordner):
        self.daten_ordner = Path(ordner) / "daten_test"
        self.daten_ordner.mkdir(parents=True, exist_ok=True)
        self.gemeldet = []

    def bestaetigen(self, frage):
        return False

    def melden(self, text):
        self.gemeldet.append(str(text))

    def sagen(self, text):
        self.gemeldet.append(str(text))

    def einstellungen(self):
        return {"anrede": "Sir", "wetter_ort": "Berlin"}

    def werkzeug(self, name, args=None):
        return f"(Test: Werkzeug {name} wuerde jetzt ausgefuehrt)"


def entwurf_testen(ordner, kern_namen=()):
    """Wird in einem eigenen Prozess ausgefuehrt (--skilltest): laden, Werkzeuge pruefen, selbsttest() ausfuehren.
    Gibt (ok, text) zurueck."""
    ordner = Path(ordner)
    zeilen = []
    try:
        neu_laden(kern_namen)
        sid = ordner.name
        modul = _modul_laden(ordner, sid)
        andere = set()
        for s in liste():
            if s["id"] != sid:
                andere.update(s["werkzeuge"])
        ws = werkzeuge_pruefen(modul, sid, belegt=andere)
        zeilen.append("Werkzeuge: " + ", ".join(w["function"]["name"] for w in ws))
        test = getattr(modul, "selbsttest", None)
        if callable(test):
            helfer = TestHelfer(ordner)
            test(helfer)
            shutil.rmtree(helfer.daten_ordner, ignore_errors=True)
            zeilen.append("selbsttest(): OK")
        else:
            zeilen.append("Kein selbsttest() vorhanden.")
        return True, "\n".join(zeilen)
    except Exception:
        return False, "\n".join(zeilen + [traceback.format_exc()[-2500:]])


def uebernehmen(entwurf, info):
    """Entwurf als Skill installieren. Eine vorhandene Version wird als skill_vorher.py gesichert. Gibt die id zurueck."""
    entwurf = Path(entwurf)
    sid = entwurf.name
    ziel = skills_ordner() / sid
    ziel.mkdir(parents=True, exist_ok=True)
    alt = ziel / "skill.py"
    if alt.exists():
        shutil.copy2(alt, ziel / "skill_vorher.py")
        info.setdefault("version", int(info_lesen(ziel).get("version", 1)) + 1)
    for datei in entwurf.iterdir():
        if datei.is_file() and datei.name not in ("skill.json",):
            shutil.copy2(datei, ziel / datei.name)
    (ziel / "daten").mkdir(exist_ok=True)
    jetzt = time.strftime("%Y-%m-%d %H:%M")
    alte_info = info_lesen(ziel)
    info = {**alte_info, **info, "geaendert": jetzt}
    info.setdefault("erstellt", alte_info.get("erstellt", jetzt))
    info.setdefault("version", 1)
    info_schreiben(ziel, info)
    shutil.rmtree(entwurf, ignore_errors=True)
    return sid


def entwurf_verwerfen(entwurf):
    shutil.rmtree(entwurf, ignore_errors=True)
