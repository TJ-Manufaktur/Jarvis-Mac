"""Kern-Umbau: Jarvis aendert seinen eigenen Quellcode - nur auf diesem Rechner, nie auf GitHub.

Ohne Quellcode keine Umbauten (dann nur Skills): Jarvis laedt seinen Quellcode NIE selbst herunter. Der Nutzer liest
ihn einmal ein (Einstellungen -> "Quellcode einlesen", ZIP oder Ordner), passend zur installierten Version.

Ordner (Windows %LOCALAPPDATA%\\Jarvis\\kern, Mac ~/Library/Application Support/Jarvis/kern):
  Quellcode/               Arbeitsstand; mit AKTIV laeuft Jarvis von hier (alle .py haben Vorrang vor den eingebauten)
  Quellcode_backup/        letzter funktionierender Stand
  Quellcode_start_backup/  der neue Stand, solange seine Diagnose nach dem Neustart noch aussteht

Ablauf eines Umbaus (Plan des Inhabers):
  1. Gibt es noch kein Quellcode_backup, wird es aus Quellcode angelegt.
  2. Jarvis baut sich um: KI plant, liefert exakte Ersetzungen, Entwurf -> Syntax -> kompletter Selbsttest.
  3. Vor dem Neustart: Entwurf wird zu Quellcode, Kopie davon = Quellcode_start_backup, Marke DIAGNOSE.
  4. Neustart mit dem neuen Kern, danach Diagnose (Start stabil + kompletter Selbsttest).
  5. Diagnose gut: Quellcode_backup loeschen, Quellcode_start_backup -> Quellcode_backup. Naechster Umbau startet direkt.
     Diagnose schlecht (oder zwei missglueckte Starts): Quellcode aus Quellcode_backup wiederherstellen, Neustart.

Geschuetzt (nie automatisch aenderbar): dieser Umbau, Updater, Waechter, Sicherung - damit der Rueckweg bleibt.
"""
import hashlib
import importlib.abc
import importlib.machinery
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

GESCHUETZT = {"kern.py", "updater.py", "mac_update.py", "waechter.py", "sichern.py", "kern_test.py", "freigabe.py",
              "freigabe_test.py"}
GESCHUETZTE_MODULE = {n[:-3] for n in GESCHUETZT}   # werden immer aus dem Original geladen, nie aus dem Quellcode-Ordner
MAX_STARTFEHLER = 2
MAX_DATEI_ZEICHEN = 60000      # ganze Datei an die KI; groessere nur in Ausschnitten
AUSSCHNITT_ZEILEN = 60
QUELLE, BACKUP, START_BACKUP = "Quellcode", "Quellcode_backup", "Quellcode_start_backup"


def basis():
    if os.environ.get("JARVIS_KERN_BASIS"):           # nur fuer Tests
        o = Path(os.environ["JARVIS_KERN_BASIS"])
    elif sys.platform == "darwin":
        o = Path.home() / "Library" / "Application Support" / "Jarvis" / "kern"
    else:
        o = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Jarvis" / "kern"
    o.mkdir(parents=True, exist_ok=True)
    return o


def quelle():
    return basis() / QUELLE


def backup():
    return basis() / BACKUP


def start_backup():
    return basis() / START_BACKUP


def _marke(name):
    return basis() / name


def ist_aktiv():
    return _marke("AKTIV").exists() and (quelle() / "assistent.py").exists()


def diagnose_offen():
    return _marke("DIAGNOSE").exists()


def protokoll(text):
    with open(basis() / "verlauf.txt", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")


# ---------------------------------------------------------------- Quellcode einlesen

STAND_DATEI = "mac_build.txt"     # Mac: "<Bau> <Commit>" - gleiche APP_VERSION in vielen Baus, darum zusaetzlich der Commit


def stand(version, stand_text=""):
    """Kennung des installierten Programms: APP_VERSION, auf dem Mac zusaetzlich '+<Commit>' aus mac_build.txt."""
    teile = (stand_text or "").split()
    return f"{version}+{teile[1][:12]}" if len(teile) >= 2 else version


def version_aus(ordner):
    p = Path(ordner) / "assistent.py"
    if not p.exists():
        return None
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', p.read_text(encoding="utf-8", errors="replace"), re.M)
    if not m:
        return None
    b = Path(ordner) / STAND_DATEI
    return stand(m.group(1), b.read_text(encoding="utf-8", errors="replace") if b.exists() else "")


def quellcode_vorhanden(version):
    """Gibt es eingelesenen Quellcode, der zur laufenden Version passt?"""
    return version_aus(quelle()) == version


def einlesen(pfad, version):
    """Quellcode aus einer ZIP-Datei oder einem Ordner uebernehmen (nur .py und CLAUDE.md des Hauptordners). Muss zur
    Version passen. Vorhandene Arbeitsstaende und Backups werden ersetzt; ein laufender Umbau wird abgeschaltet."""
    pfad = Path(pfad)
    tmp = basis() / "einlesen_tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    try:
        if pfad.is_file() and zipfile.is_zipfile(pfad):
            with zipfile.ZipFile(pfad) as z:
                namen = [i for i in z.infolist() if not i.is_dir()]
                haupt = [i for i in namen if Path(i.filename).name == "assistent.py"]
                if not haupt:
                    raise ValueError("Darin ist kein Jarvis-Quellcode (assistent.py fehlt).")
                wurzel = str(Path(haupt[0].filename).parent)
                for info in namen:
                    p = Path(info.filename)
                    if ".." in p.parts or str(p.parent) != wurzel:
                        continue                      # nur der Hauptordner des Projekts
                    if p.suffix == ".py" or p.name in ("CLAUDE.md", STAND_DATEI):
                        (tmp / p.name).write_bytes(z.read(info))
        elif pfad.is_dir():
            for p in pfad.iterdir():
                if p.is_file() and (p.suffix == ".py" or p.name in ("CLAUDE.md", STAND_DATEI)):
                    shutil.copy2(p, tmp / p.name)
        else:
            raise ValueError("Bitte eine ZIP-Datei oder einen Ordner mit dem Jarvis-Quellcode waehlen.")
        gefunden = version_aus(tmp)
        if not gefunden:
            raise ValueError("Darin ist kein Jarvis-Quellcode (assistent.py fehlt).")
        if gefunden != version:
            raise ValueError(f"Der Quellcode ist Stand {gefunden}, installiert ist {version}. Bitte den passenden "
                             "Quellcode einlesen.")
        for name in ("AKTIV", "DIAGNOSE"):
            _marke(name).unlink(missing_ok=True)
        for alt in (quelle(), backup(), start_backup()):
            if alt.exists():
                shutil.rmtree(alt)
        tmp.rename(quelle())
        original_merken()
        protokoll(f"Quellcode eingelesen: Version {version} aus {pfad.name}")
        return len(list(quelle().glob("*.py")))
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- Laden

class _KernFinder(importlib.abc.MetaPathFinder):
    def __init__(self, ordner):
        self.ordner = str(ordner)
        self.namen = {p.stem for p in Path(ordner).glob("*.py")} - GESCHUETZTE_MODULE

    def find_spec(self, name, pfad=None, ziel=None):
        if "." in name or name not in self.namen:
            return None
        return importlib.machinery.PathFinder.find_spec(name, [self.ordner])


def umleiten(version, hauptmodul_globals=None):
    """Beim Start: umgebauten Kern laden, falls aktiv und passend. Gibt den Ordner zurueck oder None.
    JARVIS_KERN_PFAD (Selbsttest eines Entwurfs) hat Vorrang; JARVIS_KERN_AUS schaltet alles ab."""
    if os.environ.get("JARVIS_KERN_AUS"):
        return None
    ordner = os.environ.get("JARVIS_KERN_PFAD")
    if not ordner:
        if not ist_aktiv():
            return None
        if version_aus(quelle()) != version:          # nach einem offiziellen Update: Original laufen lassen
            _marke("AKTIV").unlink(missing_ok=True)
            protokoll(f"Neue Jarvis-Version {version} installiert - eigener Kern abgeschaltet.")
            hinweis_setzen(f"Jarvis {version} ist installiert. Dein umgebauter Kern gehoert zur alten Version und ist "
                           "abgeschaltet. Fuer neue Umbauten bitte den passenden Quellcode einlesen.")
            return None
        if startfehler_zu_viele():
            wiederherstellen("Der umgebaute Kern ist zweimal nicht sauber gestartet.")
            if not ist_aktiv():
                return None
        start_merken()
        ordner = str(quelle())
    if not Path(ordner).is_dir():
        return None
    if not any(isinstance(f, _KernFinder) and f.ordner == str(ordner) for f in sys.meta_path):
        sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, _KernFinder)]
        sys.meta_path.insert(0, _KernFinder(ordner))
    haupt = Path(ordner) / "assistent.py"
    if hauptmodul_globals is not None and haupt.exists() and not os.environ.get("JARVIS_KERN_GELADEN"):
        os.environ["JARVIS_KERN_GELADEN"] = "1"
        haupt_alt = hauptmodul_globals.get("__file__")
        if haupt_alt and not getattr(sys, "frozen", False):
            os.environ.setdefault("JARVIS_ORIGINAL", os.path.dirname(os.path.abspath(haupt_alt)))  # Bilder, Wallpaper
        import runpy

        runpy.run_path(str(haupt), run_name="__main__")
        sys.exit(0)
    return ordner


# ---------------------------------------------------------------- Absturzschutz, Diagnose, Backups

def _starts_pfad():
    return basis() / "starts.json"


def start_merken():
    p = _starts_pfad()
    try:
        z = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        z = {}
    z["offen"] = int(z.get("offen", 0)) + 1
    p.write_text(json.dumps(z), encoding="utf-8")


def start_ok():
    """Von Jarvis aufgerufen, wenn er nach dem Start ein Weilchen stabil laeuft."""
    _starts_pfad().write_text(json.dumps({"offen": 0}), encoding="utf-8")


def startfehler_zu_viele():
    try:
        return int(json.loads(_starts_pfad().read_text(encoding="utf-8")).get("offen", 0)) >= MAX_STARTFEHLER
    except (OSError, ValueError):
        return False


def hinweis_setzen(text):
    (basis() / "HINWEIS.txt").write_text(text, encoding="utf-8")


def hinweis_abholen():
    """Meldung fuer den Nutzer (z. B. 'wiederhergestellt'), nur einmal."""
    p = basis() / "HINWEIS.txt"
    if p.exists():
        text = p.read_text(encoding="utf-8")
        p.unlink()
        return text
    return ""


def _kopieren(von, nach):
    if nach.exists():
        shutil.rmtree(nach)
    shutil.copytree(von, nach, ignore=shutil.ignore_patterns("__pycache__", "selbsttest*.txt"))


def backup_sicherstellen():
    """Schritt 1: Gibt es noch kein Quellcode_backup, wird es aus dem Quellcode angelegt."""
    if not backup().exists():
        _kopieren(quelle(), backup())
        protokoll("Quellcode_backup angelegt")


def wiederherstellen(grund):
    """Umbau fehlgeschlagen: Quellcode = Quellcode_backup (letzter funktionierender Stand)."""
    if backup().exists():
        _kopieren(backup(), quelle())
    if start_backup().exists():
        shutil.rmtree(start_backup())
    _marke("DIAGNOSE").unlink(missing_ok=True)
    start_ok()
    if not (quelle() / "assistent.py").exists():
        _marke("AKTIV").unlink(missing_ok=True)
    protokoll("WIEDERHERGESTELLT: " + grund)
    hinweis_setzen(f"{grund} Ich habe den letzten funktionierenden Stand (Quellcode_backup) wiederhergestellt.")


def aktivieren(entwurf, zusammenfassung=""):
    """Schritt 3: Entwurf wird Quellcode, Kopie = Quellcode_start_backup, danach Neustart (macht der Aufrufer)."""
    for p in Path(entwurf).glob("*.py"):
        shutil.copy2(p, quelle() / p.name)
    _kopieren(quelle(), start_backup())
    _marke("AKTIV").write_text(zusammenfassung or "aktiv", encoding="utf-8")
    _marke("DIAGNOSE").write_text(zusammenfassung or "", encoding="utf-8")
    start_ok()
    protokoll("UMGEBAUT, Diagnose nach Neustart ausstehend: " + (zusammenfassung or "")[:500])


def diagnose_abschliessen(ok, bericht=""):
    """Schritt 5 nach dem Neustart. ok -> Backups weiterschieben; sonst wiederherstellen. Gibt (ok, Meldung) zurueck."""
    zusammenfassung = _marke("DIAGNOSE").read_text(encoding="utf-8") if diagnose_offen() else ""
    if ok:
        if backup().exists():
            shutil.rmtree(backup())
        if start_backup().exists():
            start_backup().rename(backup())
        _marke("DIAGNOSE").unlink(missing_ok=True)
        protokoll("DIAGNOSE BESTANDEN - Quellcode_start_backup ist jetzt Quellcode_backup")
        return True, f"Diagnose nach dem Umbau bestanden, alles laeuft. {zusammenfassung}".strip()
    wiederherstellen("Die Diagnose nach dem Umbau ist fehlgeschlagen.")
    protokoll("Diagnose-Bericht: " + bericht[-1500:])
    hinweis_abholen()                    # die Meldung geht direkt an den Nutzer
    return False, ("Die Diagnose nach dem Umbau ist fehlgeschlagen - ich habe den letzten funktionierenden Stand "
                   "wiederhergestellt und starte neu.")


def original(version):
    """Eigene Umbauten abschalten: das eingebaute Original laeuft wieder (Ordner bleiben)."""
    for name in ("AKTIV", "DIAGNOSE"):
        _marke(name).unlink(missing_ok=True)
    start_ok()
    protokoll(f"Original {version} laeuft wieder (eigene Umbauten abgeschaltet)")


def original_merken():
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in quelle().glob("*.py")}
    (basis() / "Quellcode_original.json").write_text(json.dumps(hashes), encoding="utf-8")


def geaenderte_dateien():
    """Dateien, die sich im aktiven Quellcode vom eingelesenen Original unterscheiden (fuer die Anzeige)."""
    if not ist_aktiv():
        return []
    try:
        hashes = json.loads((basis() / "Quellcode_original.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["(unbekannt)"]
    return [p.name for p in sorted(quelle().glob("*.py"))
            if hashes.get(p.name) != hashlib.sha256(p.read_bytes()).hexdigest()]


def zustand_text(version):
    if not quellcode_vorhanden(version):
        return (f"Kein passender Quellcode eingelesen - nur Skills moeglich. (Installiert: {version}; Jarvis laedt "
                "seinen Quellcode nie selbst herunter.)")
    teile = [f"Quellcode {version} eingelesen."]
    if ist_aktiv():
        geaendert = geaenderte_dateien()
        teile.append("Jarvis laeuft vom umgebauten Kern" + (f" (geaendert: {', '.join(geaendert)})." if geaendert else "."))
    else:
        teile.append("Es laeuft das Original.")
    if diagnose_offen():
        teile.append("Diagnose des letzten Umbaus steht noch aus.")
    teile.append("Backup vorhanden." if backup().exists() else "Noch kein Backup (wird beim ersten Umbau angelegt).")
    return " ".join(teile)


# ---------------------------------------------------------------- Quellen und Aenderungen

def aktuelle_dateien():
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(quelle().glob("*.py"))}


def bauplan():
    p = quelle() / "CLAUDE.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def ausschnitte(text, begriffe, zeilen=AUSSCHNITT_ZEILEN):
    """Stellen einer grossen Datei, an denen die Begriffe vorkommen (mit Zeilennummern)."""
    alle = text.splitlines()
    treffer = set()
    for b in begriffe:
        b = str(b).strip()
        if len(b) < 3:
            continue
        for i, z in enumerate(alle):
            if b in z:
                treffer.add(i)
    bereiche = []
    for i in sorted(treffer):
        von, bis = max(0, i - zeilen // 3), min(len(alle), i + zeilen)
        if bereiche and von <= bereiche[-1][1]:
            bereiche[-1][1] = max(bereiche[-1][1], bis)
        else:
            bereiche.append([von, bis])
    return "\n...\n".join("\n".join(f"{n + 1:5d}| {alle[n]}" for n in range(von, bis)) for von, bis in bereiche[:12])


class AenderungsFehler(Exception):
    pass


def anwenden(dateien, aenderungen):
    """aenderungen: [{"datei", "alt", "neu"}] oder [{"datei", "neu_datei": text}] -> (neue {name: text}, geaendert).
    'alt' muss genau einmal vorkommen. Geschuetzte Dateien werden abgelehnt."""
    neu = dict(dateien)
    geaendert = set()
    for a in aenderungen:
        roh = str(a.get("datei", ""))
        name = Path(roh).name
        if not name.endswith(".py") or roh != name:
            raise AenderungsFehler(f"Nur .py-Dateien im Hauptordner: {roh!r}")
        if name in GESCHUETZT:
            raise AenderungsFehler(f"{name} ist geschuetzt und darf nicht automatisch geaendert werden.")
        import freigabe

        grund = freigabe.aenderung_pruefen(name, a.get("alt", ""), a.get("neu", a.get("neu_datei", "")))
        if grund:
            raise AenderungsFehler(grund)
        if "neu_datei" in a:
            if name in neu:
                raise AenderungsFehler(f"{name} gibt es schon - fuer Aenderungen alt/neu verwenden.")
            neu[name] = str(a["neu_datei"])
        else:
            if name not in neu:
                raise AenderungsFehler(f"Die Datei {name} gibt es nicht.")
            alt = str(a.get("alt", ""))
            anzahl = neu[name].count(alt) if alt else 0
            if anzahl != 1:
                raise AenderungsFehler(f"In {name} kommt die alte Stelle {anzahl}-mal vor (muss genau einmal): {alt[:120]!r}")
            neu[name] = neu[name].replace(alt, str(a.get("neu", "")), 1)
        geaendert.add(name)
    import freigabe

    fehler = freigabe.entwurf_pruefen(dateien, neu)
    if fehler:
        raise AenderungsFehler("Schutzregeln verletzt: " + "; ".join(fehler[:5]))
    return neu, geaendert


def json_aus(text):
    """Erstes JSON-Objekt aus einer KI-Antwort (auch in ```json-Bloecken)."""
    text = text or ""
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    return json.loads(m.group(1) if m else text[text.find("{"): text.rfind("}") + 1])


def entwurf_schreiben(dateien, geaendert):
    """Entwurf = kompletter Quellcode mit den neuen Aenderungen."""
    ziel = basis() / "entwurf"
    _kopieren(quelle(), ziel)
    for name in geaendert:
        (ziel / name).write_text(dateien[name], encoding="utf-8")
    return ziel


def syntax_pruefen(ordner):
    fehler = []
    for p in Path(ordner).glob("*.py"):
        try:
            compile(p.read_text(encoding="utf-8"), str(p), "exec")      # nur pruefen, nichts schreiben
        except SyntaxError as e:
            fehler.append(f"{p.name} Zeile {e.lineno}: {e.msg}")
    return fehler


def selbsttest_ausfuehren(ordner, zeitlimit=900):
    """Kompletter Selbsttest mit diesem Quellcode in einem eigenen Prozess. -> (ok, ausgabe)"""
    ergebnis_datei = basis() / f"selbsttest_{time.time_ns()}.txt"
    if getattr(sys, "frozen", False):
        befehl = [sys.executable, "--kern-test", str(ordner), str(ergebnis_datei)]
    else:
        befehl = [sys.executable, os.path.abspath(os.path.join(os.path.dirname(__file__), "assistent.py")),
                  "--kern-test", str(ordner), str(ergebnis_datei)]
    umgebung = dict(os.environ, JARVIS_KERN_PFAD=str(ordner), JARVIS_OHNE_WAECHTER="1")
    umgebung.pop("JARVIS_KERN_GELADEN", None)
    try:
        r = subprocess.run(befehl, env=umgebung, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=zeitlimit, creationflags=0x08000000 if sys.platform == "win32" else 0)
        ausgabe = ergebnis_datei.read_text(encoding="utf-8") if ergebnis_datei.exists() else (r.stdout + r.stderr)
    except subprocess.TimeoutExpired:
        return False, "Selbsttest hat zu lange gedauert."
    finally:
        ergebnis_datei.unlink(missing_ok=True)
    ok = "\nBESTANDEN" in "\n" + ausgabe and "NICHT BESTANDEN" not in ausgabe
    return ok, ausgabe[-6000:]


# ---------------------------------------------------------------- KI-Ablauf

REGELN = (
    "Du baust Jarvis um - einen persoenlichen KI-Assistenten (Python). Der Inhaber hat das ausdruecklich erlaubt. Regeln:\n"
    "- Aendere nur, was fuer den Auftrag noetig ist. Bestehende Funktionen muessen weiter gehen.\n"
    "- Sicherheitsabfragen (bestaetigen), Notbremse, Schutz geheimer Dateien, Nur-Lese-Regeln und Datenschutz bleiben "
    "erhalten - nie entfernen oder umgehen.\n"
    f"- Diese Dateien sind tabu: {', '.join(sorted(GESCHUETZT))}.\n"
    "- Code-Stil wie im Projekt: Deutsch, Bezeichner ohne Umlaute. Neue Pakete nur, wenn sie schon importiert werden.\n"
    "- APP_VERSION nicht aendern.\n"
    "- Die volle Freigabe (freigabe.py) und jede Zeile mit freigabe, geschuetzt, kern_umbau, bestaetigen, BEDIEN_STOPP, "
    "GEHEIME_DATEIEN, VERBOTEN, BOX_WERKZEUGE oder nur_haus sind tabu - nicht aendern, nicht entfernen, nicht umgehen.\n"
    "- Ist der Auftrag mit einer Aenderung am Code nicht sinnvoll machbar, sag das im Feld 'abbruch'.\n")


def umbauen(ki, version, auftrag, melden=lambda t: None, pruefen=selbsttest_ausfuehren, runden=3):
    """ki(nachrichten) -> Text. Gibt (ok, text) zurueck. Aktiviert bei Erfolg; Neustart macht der Aufrufer."""
    if not quellcode_vorhanden(version):
        return False, (f"Ohne eingelesenen Quellcode (passend zu Version {version}) kann ich mich nicht im Kern umbauen - "
                       "nur Skills. Einstellungen, System: 'Quellcode einlesen'.")
    if diagnose_offen():
        return False, "Die Diagnose des letzten Umbaus laeuft noch. Bitte kurz warten."
    backup_sicherstellen()                                                    # Schritt 1
    if not (basis() / "Quellcode_original.json").exists():
        original_merken()
    dateien = aktuelle_dateien()
    melden("Kern-Umbau: plane die Aenderung ...")
    liste = "\n".join(f"- {n} ({len(t.splitlines())} Zeilen)" for n, t in sorted(dateien.items()))
    plan = json_aus(ki([{"role": "user", "content": (
        REGELN + "\n## Bauplan (CLAUDE.md)\n" + bauplan()[:12000] + "\n\n## Dateien\n" + liste
        + f"\n\n## Auftrag\n{auftrag}\n\nWelche Dateien und Stellen brauchst du? Antworte nur mit JSON: "
        '{"dateien": ["name.py"], "suchbegriffe": ["def funktionsname", "STICHWORT"], "abbruch": ""}')}]))
    if plan.get("abbruch"):
        return False, f"Nicht umgebaut: {plan['abbruch']}"
    gewaehlt = [Path(d).name for d in plan.get("dateien", []) if Path(d).name in dateien][:6]
    begriffe = [str(b) for b in plan.get("suchbegriffe", [])][:20]
    if not gewaehlt:
        return False, "Die KI hat keine passende Datei gefunden."
    inhalt = []
    for name in gewaehlt:
        text = dateien[name]
        if len(text) <= MAX_DATEI_ZEICHEN:
            inhalt.append(f"### {name} (ganz)\n```python\n{text}\n```")
        else:
            inhalt.append(f"### {name} (Ausschnitte, Zeilennummern nur zur Orientierung)\n```python\n"
                          f"{ausschnitte(text, begriffe) or text[:MAX_DATEI_ZEICHEN]}\n```")
    nachrichten = [{"role": "user", "content": (
        REGELN + f"\n## Auftrag\n{auftrag}\n\n## Quelltext\n" + "\n\n".join(inhalt)
        + "\n\nLiefere die Aenderungen als exakte Ersetzungen. 'alt' muss Zeichen fuer Zeichen (ohne Zeilennummern) genau "
          "einmal in der Datei stehen und genug Kontext haben. Neue Dateien mit 'neu_datei'. Antworte nur mit JSON:\n"
          '{"zusammenfassung": "kurz auf Deutsch, was sich aendert", "aenderungen": [{"datei": "x.py", "alt": "...", '
          '"neu": "..."}], "abbruch": ""}')}]
    letzter_fehler = ""
    for runde in range(1, runden + 1):                                        # Schritt 2
        melden(f"Kern-Umbau: schreibe Aenderungen (Runde {runde}) ...")
        antwort_text = ki(nachrichten)
        nachrichten.append({"role": "assistant", "content": antwort_text})
        try:
            antwort = json_aus(antwort_text)
            if antwort.get("abbruch"):
                return False, f"Nicht umgebaut: {antwort['abbruch']}"
            neu, geaendert = anwenden(dateien, antwort.get("aenderungen") or [])
            if not geaendert:
                raise AenderungsFehler("Keine Aenderungen geliefert.")
            entwurf = entwurf_schreiben(neu, geaendert)
            if version_aus(entwurf) != version:
                raise AenderungsFehler("APP_VERSION darf nicht geaendert werden.")
            fehler = syntax_pruefen(entwurf)
            if fehler:
                raise AenderungsFehler("Syntaxfehler:\n" + "\n".join(fehler)[:3000])
            melden("Kern-Umbau: Selbsttest mit dem neuen Kern laeuft (dauert ein paar Minuten) ...")
            ok, ausgabe = pruefen(entwurf)
            if not ok:
                raise AenderungsFehler("Selbsttest nicht bestanden:\n" + ausgabe[-3000:])
        except (ValueError, AenderungsFehler) as e:
            letzter_fehler = str(e)
            protokoll(f"Runde {runde} fehlgeschlagen: {letzter_fehler[:400]}")
            nachrichten.append({"role": "user", "content": f"Das ging nicht:\n{letzter_fehler}\n\nKorrigiere es. Die "
                                "Aenderungen beziehen sich wieder auf den ORIGINAL-Quelltext von oben. Nur JSON wie vorher."})
            continue
        zusammenfassung = str(antwort.get("zusammenfassung") or auftrag)[:800]
        aktivieren(entwurf, zusammenfassung)                                  # Schritt 3
        shutil.rmtree(entwurf, ignore_errors=True)
        return True, f"{zusammenfassung} (geaendert: {', '.join(sorted(geaendert))})"
    return False, f"Umbau nach {runden} Versuchen aufgegeben. Letzter Fehler: {letzter_fehler[:600]}"
