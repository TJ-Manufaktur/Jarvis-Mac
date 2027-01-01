"""Fruehere Gespraeche: lokal speichern, auflisten, suchen, wieder oeffnen (wie bei ChatGPT/Claude).

Ablage: <Datenordner>/gespraeche/<profil>/<id>.json - nur Text (Nutzer/Assistent), keine Werkzeuge, Bilder oder
Anhaenge. Gast-Gespraeche, Box- und Twitch-Anfragen werden nie gespeichert (die laufen ueber eigene Assistenten).
Nichts davon verlaesst den PC.
"""
import json
import re
import secrets
import time
from pathlib import Path

TITEL_LAENGE = 48
MAX_NACHRICHTEN = 400          # sehr lange Gespraeche: nur die letzten behalten
GAST = "gast"


def _sauber(name):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(name or "haupt"))[:40] or "haupt"


def ordner(basis, profil):
    return Path(basis) / "gespraeche" / _sauber(profil)


def neue_id():
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)


def titel_aus(nachrichten):
    for rolle, text in nachrichten:
        if rolle == "user" and str(text).strip():
            t = " ".join(str(text).split())
            return t if len(t) <= TITEL_LAENGE else t[:TITEL_LAENGE - 1].rstrip() + "\u2026"
    return "Gespraech"


def _pfad(basis, profil, gid):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}", str(gid)):
        raise ValueError("ungueltige Gespraechs-ID")
    return ordner(basis, profil) / f"{gid}.json"


def speichern(basis, profil, gid, nachrichten, titel=None):
    """nachrichten: [(rolle, text), ...] mit rolle user/assistant. Gibt den Titel zurueck (None = nichts gespeichert)."""
    if profil == GAST:
        return None
    nachrichten = [(r, str(t)) for r, t in nachrichten if r in ("user", "assistant") and str(t).strip()]
    if not any(r == "user" for r, _ in nachrichten):
        return None
    pfad = _pfad(basis, profil, gid)
    alt = lesen_datei(pfad) or {}
    jetzt = time.time()
    daten = {
        "id": gid,
        "titel": titel or alt.get("titel") or titel_aus(nachrichten),
        "eigener_titel": bool(alt.get("eigener_titel")),
        "erstellt": alt.get("erstellt", jetzt),
        "geaendert": jetzt,
        "nachrichten": [{"rolle": r, "text": t} for r, t in nachrichten[-MAX_NACHRICHTEN:]],
    }
    if alt.get("eigener_titel"):
        daten["titel"] = alt["titel"]
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_suffix(".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(pfad)
    return daten["titel"]


def lesen_datei(pfad):
    try:
        return json.loads(Path(pfad).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def laden(basis, profil, gid):
    return lesen_datei(_pfad(basis, profil, gid))


def liste(basis, profil, suche=""):
    """Neueste zuerst: [{'id','titel','geaendert','anzahl','treffer'}]. suche durchsucht Titel und Text."""
    suche = str(suche or "").strip().lower()
    ergebnis = []
    o = ordner(basis, profil)
    if not o.exists():
        return ergebnis
    for pfad in o.glob("*.json"):
        d = lesen_datei(pfad)
        if not d or "id" not in d:
            continue
        treffer = ""
        if suche:
            if suche in d.get("titel", "").lower():
                treffer = d.get("titel", "")
            else:
                for n in d.get("nachrichten", []):
                    text = n.get("text", "")
                    i = text.lower().find(suche)
                    if i >= 0:
                        treffer = ("\u2026" if i > 30 else "") + text[max(0, i - 30):i + 60].replace("\n", " ")
                        break
            if not treffer:
                continue
        ergebnis.append({"id": d["id"], "titel": d.get("titel", "Gespraech"), "geaendert": d.get("geaendert", 0),
                         "anzahl": len(d.get("nachrichten", [])), "treffer": treffer})
    ergebnis.sort(key=lambda e: e["geaendert"], reverse=True)
    return ergebnis


def umbenennen(basis, profil, gid, titel):
    pfad = _pfad(basis, profil, gid)
    d = lesen_datei(pfad)
    titel = " ".join(str(titel or "").split())[:80]
    if not d or not titel:
        return False
    d["titel"], d["eigener_titel"] = titel, True
    pfad.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return True


def loeschen(basis, profil, gid):
    pfad = _pfad(basis, profil, gid)
    if pfad.exists():
        pfad.unlink()
        return True
    return False


def alle_loeschen(basis, profil=None):
    """profil=None: alle Profile. Gibt die Anzahl geloeschter Gespraeche zurueck."""
    wurzel = Path(basis) / "gespraeche"
    ordner_liste = [ordner(basis, profil)] if profil else ([p for p in wurzel.iterdir() if p.is_dir()]
                                                              if wurzel.exists() else [])
    n = 0
    for o in ordner_liste:
        for pfad in o.glob("*.json"):
            pfad.unlink()
            n += 1
    return n


def aufraeumen(basis, tage):
    """Loescht Gespraeche, die laenger als `tage` nicht geaendert wurden (tage <= 0: nichts)."""
    if not tage or tage <= 0:
        return 0
    grenze, n = time.time() - tage * 86400, 0
    wurzel = Path(basis) / "gespraeche"
    for pfad in wurzel.glob("*/*.json") if wurzel.exists() else []:
        d = lesen_datei(pfad) or {}
        if d.get("geaendert", 0) < grenze:
            pfad.unlink()
            n += 1
    return n


def anzahl(basis):
    wurzel = Path(basis) / "gespraeche"
    return sum(1 for _ in wurzel.glob("*/*.json")) if wurzel.exists() else 0


def datum_text(zeit):
    """'heute 14:05', 'gestern', sonst '03.01.'"""
    t, jetzt = time.localtime(zeit), time.localtime()
    if t.tm_yday == jetzt.tm_yday and t.tm_year == jetzt.tm_year:
        return time.strftime("heute %H:%M", t)
    if (time.mktime(jetzt) - zeit) < 2 * 86400 and (jetzt.tm_yday - t.tm_yday) % 366 == 1:
        return "gestern"
    return time.strftime("%d.%m." if t.tm_year == jetzt.tm_year else "%d.%m.%Y", t)
