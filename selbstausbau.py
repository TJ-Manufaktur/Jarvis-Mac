"""Selbst-Ausbau: Jarvis baut sich auf Auftrag neue Faehigkeiten als lokale Skills.

Der Kern von Jarvis kommt nur von GitHub (Updates). Selbst gebaute Skills liegen im Installationsordner unter
Skills/<id>/ und werden nie hochgeladen - so kann niemand ueber Jarvis das GitHub-Projekt veraendern.

Ablauf:
  1. Die eingestellte KI (Claude, ChatGPT, Gemini ...) schreibt skill.py nach festen Regeln
  2. Jarvis testet den Entwurf in einem eigenen Prozess (laden, Werkzeuge pruefen, selbsttest())
  3. Bei Fehlern bis zu zwei Reparatur-Runden
  4. Der Nutzer sieht Code und Testergebnis und entscheidet: Skill aktivieren oder verwerfen
"""

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import skills

KEIN_FENSTER = 0x08000000 if sys.platform == "win32" else 0
REPARATUR_RUNDEN = 2

ANLEITUNG = '''Du schreibst einen SKILL fuer Jarvis, einen persoenlichen KI-Desktop-Assistenten fuer Windows (Python 3.12).
Ein Skill ist EINE Python-Datei skill.py, die Jarvis neue Werkzeuge gibt. Jarvis' KI ruft diese Werkzeuge auf, wenn
der Nutzer etwas Passendes moechte. Der Kern von Jarvis wird NICHT veraendert.

Pflichtinhalt von skill.py:
    NAME = "Kurzer deutscher Titel"
    BESCHREIBUNG = "Ein Satz, was der Skill kann"
    WERKZEUGE = [
        {"name": "eindeutiger_name",          # nur a-z, 0-9, _ ; 3-50 Zeichen; nicht wie vorhandene Werkzeuge
         "description": "Wann und wofuer die KI dieses Werkzeug nutzen soll (konkret, deutsch).",
         "parameters": {"type": "object",
                        "properties": {"text": {"type": "string", "description": "..."}},   # mindestens EINE Eigenschaft
                        "required": []}},
    ]

    def ausfuehren(werkzeug, args, jarvis):
        """werkzeug = Name, args = dict. Gibt einen kurzen deutschen Ergebnistext (str) zurueck."""
        ...

    def beim_start(jarvis):               # OPTIONAL
        """Wird beim Start von Jarvis automatisch aufgerufen, wenn der Skill eingeschaltet ist - fuer alles, was ohne
        Befehl laufen soll (z. B. eine Ueberwachung im Hintergrund). Muss sofort zurueckkehren: Dauerhaftes in einem
        threading.Thread(daemon=True). Gibt einen kurzen Text zurueck. Nichts Riskantes ohne jarvis.bestaetigen."""
        ...
    def selbsttest(jarvis):
        """Prueft die Logik OHNE Internet, Mikrofon oder echte Geraete; assert bei Fehlern."""
        ...

Das jarvis-Objekt:
    jarvis.daten_ordner            -> pathlib.Path, eigener Ordner fuer Dateien/JSON des Skills
    jarvis.bestaetigen(frage)      -> bool, fragt den Nutzer mit Ja/Nein-Fenster
    jarvis.melden(text)            -> zeigt eine Meldung im Chat-Fenster (auch aus Hintergrund-Threads erlaubt)
    jarvis.sagen(text)             -> spricht einen kurzen Satz (z. B. fuer Hinweise aus einem Hintergrund-Thread)
    jarvis.einstellungen()         -> dict (Kopie, ohne Geheimnisse), z. B. "anrede", "wetter_ort"
    jarvis.werkzeug(name, args)    -> ruft ein eingebautes Jarvis-Werkzeug auf und gibt dessen Text zurueck, z. B.
                                      "wetter" {"ort": ...}, "websuche" {"suchbegriff": ...}, "webseite_abrufen" {"url": ...},
                                      "ha_aktion" {"domain","service","entity_id"}, "programm_starten" {"name": ...}, "oeffnen" {"ziel": ...},
                                      "erinnerung_stellen", "liste", "pc_steuern", "systemstatus", "zwischenablage"

Regeln:
- Nur Standardbibliothek sowie requests, bs4, PIL, numpy, psutil. Keine weiteren Pakete. Imports von Fremdpaketen erst
  innerhalb von Funktionen.
- Netzwerkzugriffe mit timeout (max. 20 s). Fehler abfangen und als verstaendlichen Text zurueckgeben.
- Riskantes (Dateien ausserhalb von jarvis.daten_ordner schreiben oder loeschen, Geld, Nachrichten senden,
  Schloesser/Alarm) NUR nach jarvis.bestaetigen(...). Im Test liefert bestaetigen() immer False.
- Nichts im Jarvis-Programmordner ausser jarvis.daten_ordner veraendern. Keine Passwoerter, Schluessel oder
  persoenlichen Daten in den Code schreiben. Keine Adminrechte.
- Hintergrund-Aufgaben nur als daemon-Thread und nur, wenn der Auftrag es verlangt.
- Ergebnistexte werden vorgelesen: kurz, ohne Markdown.
- Bezeichner deutsch ohne Umlaute.
{{PLATTFORM}}
Antworte GENAU in diesem Format und mit nichts anderem:
ID: <skill-id, a-z 0-9 _, 3-40 Zeichen>
TITEL: <kurzer Titel>
BESCHREIBUNG: <ein Satz>
HINWEISE: <was der Nutzer wissen oder einstellen muss, oder 'keine'>
```python
<der komplette Inhalt von skill.py>
```'''

if sys.platform == "darwin":
    # Jarvis laeuft hier auf einem Mac: keine Windows-Wege vorschlagen lassen
    ANLEITUNG = ANLEITUNG.replace("Assistenten fuer Windows", "Assistenten fuer macOS").replace("{{PLATTFORM}}", (
        "- Jarvis laeuft auf macOS: keine Windows-Befehle (PowerShell, winreg, ctypes.windll, os.startfile). Programme, "
        "Dateien und Webseiten ueber jarvis.werkzeug('programm_starten'/'oeffnen'). Mac-Befehle (open, osascript, say, "
        "pmset) per subprocess nur mit timeout und - wenn sie etwas veraendern - nur nach jarvis.bestaetigen(...).\n"))
else:
    ANLEITUNG = ANLEITUNG.replace("{{PLATTFORM}}", "")


class AusbauFehler(Exception):
    pass


def antwort_parsen(text):
    text = (text or "").strip()

    def feld(name):
        m = re.search(rf"^{name}:\s*(.+)$", text, flags=re.M)
        return m.group(1).strip() if m else ""

    code = re.search(r"```(?:python|py)?\s*\n(.*?)```", text, flags=re.S)
    if not code:
        raise AusbauFehler("Die KI hat keinen Python-Code geliefert.\n\n" + text[:600])
    return {
        "id": feld("ID"),
        "titel": feld("TITEL")[:120] or "Neuer Skill",
        "beschreibung": feld("BESCHREIBUNG")[:300],
        "hinweise": feld("HINWEISE")[:600],
        "code": code.group(1).strip() + "\n",
    }


def test_befehl(ordner, ergebnisdatei):
    """Testet den Entwurf in einem eigenen Prozess (Absturz oder Endlosschleife legen Jarvis nicht lahm)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--skilltest", str(ordner), str(ergebnisdatei)]
    return [sys.executable, str(Path(__file__).resolve().parent / "assistent.py"), "--skilltest", str(ordner), str(ergebnisdatei)]


def entwurf_testen(ordner, timeout=90):
    ergebnisdatei = Path(tempfile.gettempdir()) / f"jarvis_skilltest_{os.getpid()}_{int(time.time() * 1000)}.txt"
    try:
        r = subprocess.run(test_befehl(ordner, ergebnisdatei), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=KEIN_FENSTER)
    except subprocess.TimeoutExpired:
        return False, f"Der Test lief laenger als {timeout} Sekunden (Endlosschleife oder blockierender Aufruf beim Laden?)."
    try:
        ausgabe = ergebnisdatei.read_text(encoding="utf-8")
        ergebnisdatei.unlink()
    except OSError:
        ausgabe = ((r.stdout or "") + "\n" + (r.stderr or "")).strip() or f"Kein Testergebnis (Exitcode {r.returncode})."
    return r.returncode == 0 and "SKILLTEST OK" in ausgabe, ausgabe[-3000:]


def ausbauen(ki, auftrag, kern_namen, status, skill_id=None, protokoll=None):
    """ki(nachrichten) -> Antworttext. Erstellt und testet einen Entwurf. Gibt ein Ergebnis-dict zurueck."""
    vorhanden = ""
    if skill_id:
        alt = skills.skills_ordner() / skill_id / "skill.py"
        if not alt.exists():
            raise AusbauFehler(f"Den Skill '{skill_id}' gibt es nicht.")
        vorhanden = (f"\n\nAENDERE diesen vorhandenen Skill (ID bleibt '{skill_id}'), behalte funktionierende Teile:\n"
                     f"```python\n{alt.read_text(encoding='utf-8')}\n```")
    andere = [f"- {s['id']}: {s['titel']} ({', '.join(s['werkzeuge'])})" for s in skills.liste() if s["id"] != skill_id]
    kontext = ("\n\nBereits vergebene Werkzeugnamen (nicht verwenden): " + ", ".join(sorted(kern_namen))
               + ("\nVorhandene Skills:\n" + "\n".join(andere) if andere else ""))
    nachrichten = [{"role": "system", "content": ANLEITUNG + kontext},
                   {"role": "user", "content": f"Auftrag des Nutzers:\n{auftrag}{vorhanden}"}]

    status("Ausbau: die KI schreibt den Skill ...")
    antwort = ki(nachrichten)
    _protokollieren(protokoll, "ENTWURF", auftrag, antwort)
    teile = antwort_parsen(antwort)
    sid = skill_id or (teile["id"] if skills.ID_MUSTER.match(teile["id"] or "") else skills.id_aus_text(teile["titel"]))
    if not skill_id and (skills.skills_ordner() / sid).exists():
        sid = f"{sid[:34]}_{time.strftime('%H%M%S')}"
    entwurf = skills.entwurf_ordner() / sid
    skills.entwurf_verwerfen(entwurf)
    entwurf.mkdir(parents=True)

    runde = 0
    while True:
        (entwurf / "skill.py").write_text(teile["code"], encoding="utf-8")
        status("Ausbau: teste den Skill ..." if runde == 0 else f"Ausbau: teste die Reparatur ({runde}) ...")
        ok, test_text = entwurf_testen(entwurf)
        if ok or runde >= REPARATUR_RUNDEN:
            break
        runde += 1
        status(f"Ausbau: Test fehlgeschlagen, die KI repariert ({runde}/{REPARATUR_RUNDEN}) ...")
        nachrichten += [{"role": "assistant", "content": antwort},
                        {"role": "user", "content": f"Der Test ist fehlgeschlagen:\n{test_text}\n\nBehebe den Fehler, ohne die "
                                                    "Funktion zu entfernen. Antworte wieder im vollstaendigen Format."}]
        antwort = ki(nachrichten)
        _protokollieren(protokoll, f"REPARATUR {runde}", auftrag, antwort)
        try:
            neu = antwort_parsen(antwort)
        except AusbauFehler:
            break
        teile = {**teile, **{k: v for k, v in neu.items() if v and k != "id"}}

    return {**teile, "id": sid, "auftrag": auftrag, "entwurf": str(entwurf), "test_ok": ok, "test_text": test_text,
            "aenderung": bool(skill_id), "reparaturen": runde}


def uebernehmen(ergebnis):
    return skills.uebernehmen(ergebnis["entwurf"], {
        "titel": ergebnis["titel"], "beschreibung": ergebnis["beschreibung"], "hinweise": ergebnis.get("hinweise", ""),
        "auftrag": ergebnis["auftrag"][:2000]})


def verwerfen(ergebnis):
    skills.entwurf_verwerfen(ergebnis["entwurf"])


def _protokollieren(protokoll, art, auftrag, antwort):
    if not protokoll:
        return
    try:
        with open(protokoll, "a", encoding="utf-8") as f:
            f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} {art} =====\nAUFTRAG:\n{auftrag}\n\nANTWORT:\n{antwort[-20000:]}\n")
    except OSError:
        pass
