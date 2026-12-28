"""Alltagsfunktionen: Timer, Wecker, Erinnerungen, Wetter, Nachrichten, Listen, PC-Steuerung, Systemstatus.

Alles laeuft lokal bzw. ueber kostenlose Dienste ohne Schluessel (Open-Meteo, RSS-Feeds).
"""

import datetime as dt
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

KEIN_FENSTER = 0x08000000 if sys.platform == "win32" else 0
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _json_laden(pfad, standard):
    try:
        return json.loads(Path(pfad).read_text(encoding="utf-8"))
    except Exception:
        return standard


def _json_speichern(pfad, daten):
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_suffix(".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(pfad)


def _norm(text):
    t = (text or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9: ]", " ", t)).strip()


def zeit_sprechen(zeitpunkt, jetzt=None):
    """'heute um 7:30 Uhr', 'morgen um 18 Uhr', 'am Freitag um 9:15 Uhr', 'am 24.12. um 8 Uhr'."""
    jetzt = jetzt or dt.datetime.now()
    uhr = f"{zeitpunkt.hour}:{zeitpunkt.minute:02d} Uhr" if zeitpunkt.minute else f"{zeitpunkt.hour} Uhr"
    tage = (zeitpunkt.date() - jetzt.date()).days
    if tage == 0:
        tag = "heute"
    elif tage == 1:
        tag = "morgen"
    elif tage == 2:
        tag = "uebermorgen"
    elif 2 < tage < 7:
        tag = "am " + WOCHENTAGE[zeitpunkt.weekday()]
    else:
        tag = f"am {zeitpunkt.day}.{zeitpunkt.month}."
    return f"{tag} um {uhr}"


def dauer_sprechen(sekunden):
    sekunden = int(round(sekunden))
    h, rest = divmod(sekunden, 3600)
    m, s = divmod(rest, 60)
    teile = []
    if h:
        teile.append("eine Stunde" if h == 1 else f"{h} Stunden")
    if m:
        teile.append("eine Minute" if m == 1 else f"{m} Minuten")
    if s and not h:
        teile.append("eine Sekunde" if s == 1 else f"{s} Sekunden")
    return " und ".join(teile) or "0 Sekunden"


# ================================================================ Timer, Wecker, Erinnerungen

def _stamm(wort):
    """'Nudeln' ~ 'Nudel', 'Eier' ~ 'Ei': grobe Grundform fuer den Namensvergleich."""
    w = _norm(wort)
    for endung in ("en", "er", "n", "e", "s"):
        if len(w) > 3 and w.endswith(endung):
            return w[: -len(endung)]
    return w


def _stichwort_passt(stichwort, text):
    """Passt der Timer-Name? 'Ofen' trifft 'Ofen', 'nudeln' trifft 'Nudel', 'die Pizza' trifft 'Pizza'."""
    worte = [_stamm(w) for w in _norm(stichwort).split() if w not in ("der", "die", "das", "den", "dem", "fuer", "beim", "bei")]
    ziel = [_stamm(w) for w in _norm(text).split()]
    return bool(worte) and all(any(w == z or (len(w) > 3 and (w in z or z in w)) for z in ziel) for w in worte)


class Planer:
    """Speichert Timer/Wecker/Erinnerungen in einer Datei und meldet faellige ueber bei_faellig(eintrag)."""

    def __init__(self, pfad, bei_faellig=None):
        self.pfad = Path(pfad)
        self.bei_faellig = bei_faellig
        self._lock = threading.RLock()
        self.eintraege = _json_laden(self.pfad, [])
        self._ende = threading.Event()

    def _speichern(self):
        _json_speichern(self.pfad, self.eintraege)

    def stellen(self, art="erinnerung", text="", in_minuten=None, in_sekunden=None, uhrzeit=None, datum=None,
                wiederholen=None, profil=None, jetzt=None, box=None):
        """art: timer | wecker | erinnerung. box: an welcher Jarvis-Box es gestellt wurde (klingelt dann auch dort).
        Gibt (eintrag, Bestaetigungssatz) zurueck."""
        jetzt = jetzt or dt.datetime.now()
        art = art if art in ("timer", "wecker", "erinnerung") else "erinnerung"
        if in_minuten is not None or in_sekunden is not None:
            sek = float(in_minuten or 0) * 60 + float(in_sekunden or 0)
            if sek <= 0:
                raise ValueError("Die Dauer muss groesser als null sein.")
            zeitpunkt = jetzt + dt.timedelta(seconds=sek)
        elif uhrzeit:
            m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?", str(uhrzeit).strip())
            if not m or int(m.group(1)) > 23 or int(m.group(2) or 0) > 59:
                raise ValueError(f"Uhrzeit {uhrzeit} verstehe ich nicht (Format HH:MM).")
            tag = dt.date.fromisoformat(datum) if datum else jetzt.date()
            zeitpunkt = dt.datetime.combine(tag, dt.time(int(m.group(1)), int(m.group(2) or 0)))
            if zeitpunkt <= jetzt:
                if datum:
                    raise ValueError("Dieser Zeitpunkt liegt in der Vergangenheit.")
                zeitpunkt += dt.timedelta(days=1)
        else:
            raise ValueError("Wann denn? Bitte eine Dauer oder Uhrzeit nennen.")
        if wiederholen not in (None, "", "taeglich", "werktags", "woechentlich"):
            wiederholen = None
        if wiederholen == "werktags":
            while zeitpunkt.weekday() >= 5:
                zeitpunkt += dt.timedelta(days=1)
        eintrag = {"id": uuid.uuid4().hex[:6], "art": art, "zeit": zeitpunkt.isoformat(timespec="seconds"),
                   "text": (text or "").strip()[:200], "wiederholen": wiederholen or None, "profil": profil,
                   "erstellt": jetzt.isoformat(timespec="seconds"),
                   "dauer": round((zeitpunkt - jetzt).total_seconds()) if art == "timer" else None, "box": box}
        with self._lock:
            self.eintraege.append(eintrag)
            self._speichern()
        if art == "timer":
            satz = f"Timer fuer {dauer_sprechen(eintrag['dauer'])} laeuft" + (f": {eintrag['text']}." if eintrag["text"] else ".")
        elif art == "wecker":
            satz = f"Wecker gestellt fuer {zeit_sprechen(zeitpunkt, jetzt)}" + (
                {"taeglich": ", jeden Tag", "werktags": ", an Werktagen", "woechentlich": ", jede Woche"}.get(wiederholen, "")) + "."
        else:
            satz = f"Ich erinnere dich {zeit_sprechen(zeitpunkt, jetzt)}" + (f" an: {eintrag['text']}." if eintrag["text"] else ".")
        return eintrag, satz

    def liste(self, art=None, jetzt=None, stichwort=None):
        jetzt = jetzt or dt.datetime.now()
        with self._lock:
            daten = [e for e in self.eintraege if (not art or e["art"] == art)
                     and (not stichwort or _stichwort_passt(stichwort, e["text"]))]
        daten.sort(key=lambda e: e["zeit"])
        zeilen = []
        for e in daten:
            z = dt.datetime.fromisoformat(e["zeit"])
            if e["art"] == "timer":
                rest = max(0, (z - jetzt).total_seconds())
                zeilen.append(f"[{e['id']}] Timer{(' ' + e['text']) if e['text'] else ''}: noch {dauer_sprechen(rest)}")
            else:
                zeilen.append(f"[{e['id']}] {'Wecker' if e['art'] == 'wecker' else 'Erinnerung'} {zeit_sprechen(z, jetzt)}"
                              + (f" ({e['wiederholen']})" if e.get("wiederholen") else "") + (f": {e['text']}" if e["text"] else ""))
        return zeilen

    def loeschen(self, art=None, stichwort=None, eintrag_id=None, alle=False):
        with self._lock:
            vorher = len(self.eintraege)
            def trifft(e):
                if eintrag_id:
                    return e["id"] == eintrag_id
                if art and e["art"] != art:
                    return False
                if stichwort:
                    return _stichwort_passt(stichwort, e["text"])
                return True
            if not (alle or art or stichwort or eintrag_id):
                return 0
            if not alle and art and not stichwort and not eintrag_id:
                # "Timer aus" ohne Angabe: nur den naechsten loeschen, wenn mehrere da sind
                passende = sorted([e for e in self.eintraege if e["art"] == art], key=lambda e: e["zeit"])
                weg = {passende[0]["id"]} if passende else set()
                self.eintraege = [e for e in self.eintraege if e["id"] not in weg]
            else:
                self.eintraege = [e for e in self.eintraege if not trifft(e)]
            self._speichern()
            return vorher - len(self.eintraege)

    def faellige(self, jetzt=None):
        """Faellige Eintraege herausnehmen (Wiederholungen neu planen)."""
        jetzt = jetzt or dt.datetime.now()
        faellig = []
        with self._lock:
            bleiben = []
            for e in self.eintraege:
                z = dt.datetime.fromisoformat(e["zeit"])
                if z > jetzt:
                    bleiben.append(e)
                    continue
                faellig.append(dict(e))
                if e.get("wiederholen"):
                    schritt = 7 if e["wiederholen"] == "woechentlich" else 1
                    while z <= jetzt:
                        z += dt.timedelta(days=schritt)
                        if e["wiederholen"] == "werktags":
                            while z.weekday() >= 5:
                                z += dt.timedelta(days=1)
                    e["zeit"] = z.isoformat(timespec="seconds")
                    bleiben.append(e)
            if faellig:
                self.eintraege = bleiben
                self._speichern()
        return faellig

    def verpasste_beim_start(self, jetzt=None):
        """Beim Start: was faellig wurde, waehrend Jarvis aus war. Timer verfallen still, alte Wecker auch."""
        jetzt = jetzt or dt.datetime.now()
        verpasst = []
        for e in self.faellige(jetzt):
            alter = (jetzt - dt.datetime.fromisoformat(e["zeit"])).total_seconds()
            if e["art"] == "timer" or alter > 12 * 3600 or (e["art"] == "wecker" and alter > 1800):
                continue
            verpasst.append(e)
        return verpasst

    def starten(self):
        def schleife():
            while not self._ende.wait(1.0):
                try:
                    for e in self.faellige():
                        if self.bei_faellig:
                            self.bei_faellig(e)
                except Exception as fehler:
                    print(f"Planer: {fehler}")
        threading.Thread(target=schleife, daemon=True).start()

    def anhalten(self):
        self._ende.set()


_ZAHLWOERTER = {"ein": 1, "eine": 1, "einen": 1, "einer": 1, "zwei": 2, "drei": 3, "vier": 4, "fuenf": 5, "sechs": 6,
                "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwoelf": 12, "fuenfzehn": 15,
                "zwanzig": 20, "dreissig": 30, "vierzig": 40, "fuenfundvierzig": 45, "sechzig": 60, "neunzig": 90}


def _zahl(wort):
    if wort is None:
        return None
    wort = wort.strip()
    if wort.isdigit():
        return int(wort)
    return _ZAHLWOERTER.get(wort)


def _dauer_aus_text(t):
    """'10 minuten', 'eine halbe stunde', '1 stunde und 20 minuten', '90 sekunden' -> Sekunden."""
    if re.search(r"\b(eine )?halbe stunde\b", t):
        return 1800
    if re.search(r"\beine viertelstunde\b|\bviertel stunde\b", t):
        return 900
    if re.search(r"\b(eineinhalb|anderthalb) stunden?\b", t):
        return 5400
    sek = 0
    gefunden = False
    for zahl, einheit in re.findall(r"(\d+|[a-z]+) (stunden?|std|minuten?|min|sekunden?|sek)\b", t):
        z = _zahl(zahl)
        if z is None:
            continue
        gefunden = True
        sek += z * (3600 if einheit.startswith(("stunde", "std")) else 60 if einheit.startswith("min") else 1)
    return sek if gefunden else None


def _original_rest(text, muster):
    """Holt einen Teil (z. B. den Erinnerungstext) aus dem Originalsatz - mit Umlauten und Gross-/Kleinschreibung."""
    o = re.sub(r"\s+", " ", re.sub(r"[^\w:' -]", " ", text or "")).strip()
    m = re.search(muster, o, flags=re.I)
    return m.group(1).strip(" -") if m else ""


_KEIN_TIMERNAME = {"den", "der", "die", "das", "mein", "dein", "einen", "ein", "alle", "sleep", "schlaf", "einschlaf"}


def _timer_name(text):
    """'Ofentimer 20 Minuten' -> 'Ofen', 'Timer für die Nudeln auf 8 Minuten' -> 'Nudeln', sonst ''."""
    o = re.sub(r"\s+", " ", re.sub(r"[^\w ]", " ", text or "")).strip()
    m = re.search(r"\b(\w{2,}?)timer\b", o, flags=re.I)
    if m and _norm(m.group(1)) not in _KEIN_TIMERNAME and not re.fullmatch(r"(?i)(stell|start|setz)e?", m.group(1)):
        return m.group(1)[:1].upper() + m.group(1)[1:].lower()
    m = re.search(r"\b(?:für|fuer) (?:den |die |das |der )?(.+)$", o, flags=re.I)
    if not m:
        return ""
    name = re.split(r"\s(?:auf|von|mit|in|für|fuer|stellen|starten)\b|\s\d|\s(?:eine?n?|zwei|drei|vier|fünf|fuenf|zehn|zwanzig|"
                    r"dreißig|dreissig|halbe|viertel)\b", " " + m.group(1), flags=re.I)[0].strip()
    if not name or re.search(r"\b(minuten?|sekunden?|stunden?)\b", name, flags=re.I) or len(name.split()) > 3:
        return ""
    return name


def lokaler_befehl(text):
    """Schnelle Befehle ohne KI. Gibt (aktion, daten) zurueck oder None.
    aktion: timer, wecker, erinnerung, loeschen, status, schlummern."""
    t = _norm(text)
    t = re.sub(r"\b(hey|jarvis|bitte|mal|sir|doch|kannst du|koenntest du)\b", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t or len(t.split()) > 16:
        return None
    if re.fullmatch(r"(timer|den timer|alle timer) (aus|stopp|stop|abbrechen|loeschen|beenden|ausschalten)|(loesch|stopp|beende)(e)? (den |alle )?timer", t):
        return "loeschen", {"art": "timer", "alle": t.startswith("alle") or " alle " in t}
    if re.fullmatch(r"(wecker|den wecker) (aus|loeschen|abbrechen|ausschalten)|(loesch|stell)(e)? (den )?wecker (aus|ab)?", t):
        return "loeschen", {"art": "wecker"}
    if re.fullmatch(r"wie lange (laeuft|dauert|geht) (der |mein )?timer( noch)?|wie viel zeit (hat|bleibt) (der |beim )?timer( noch)?|timer status", t):
        return "status", {"art": "timer"}
    if re.fullmatch(r"welche (timer|wecker|erinnerungen) (habe ich|gibt es|laufen|sind gestellt)( gestellt)?", t):
        art = re.search(r"timer|wecker|erinnerungen", t).group(0)
        return "status", {"art": {"erinnerungen": "erinnerung"}.get(art, art)}
    m = re.fullmatch(r"(?:schlummern|snooze|noch (\w+) minuten(?: schlafen)?)", t)
    if m:
        return "schlummern", {"minuten": _zahl(m.group(1)) or 9}
    # Timer mit Namen: "Ofentimer aus", "wie lange noch beim Ofen?"
    m = (re.fullmatch(r"(?:den |der )?(\w{2,}?)timer (?:aus|stopp|stop|abbrechen|loeschen|beenden|ausschalten)", t)
         or re.fullmatch(r"(?:loesch|stopp|beend|stell)e? (?:den )?(\w{2,}?)timer(?: aus| ab)?", t)
         or re.fullmatch(r"(?:den |der )?timer (?:fuer|von) (?:den |die |das |der )?(\D+?) (?:aus|stopp|stop|abbrechen|loeschen|beenden)", t))
    if m and m.group(1) not in _KEIN_TIMERNAME:
        return "loeschen", {"art": "timer", "stichwort": m.group(1)}
    m = (re.fullmatch(r"wie (?:lange|viel zeit) (?:laeuft|dauert|braucht|hat|bleibt)? ?(?:der |die |das |den |mein |beim )?(\w{2,}?)timer(?: noch)?", t)
         or re.fullmatch(r"wie lange (?:noch|dauert es noch|braucht es noch|laeuft es noch) (?:beim|bei der|bei den|bei dem|fuer die|fuer den|fuer das|fuer) (\D+?)", t)
         or re.fullmatch(r"wie lange (?:brauchen|braucht|dauert|dauern) (?:die|der|das|den) (\D+?) noch", t))
    if m and m.group(1) not in _KEIN_TIMERNAME:
        return "status", {"art": "timer", "stichwort": m.group(1)}
    # Timer
    if re.search(r"\b\w*timer\b", t) or re.fullmatch(r"(\w+) (minuten|sekunden|stunden?)", t):
        sek = _dauer_aus_text(t)
        if sek and not re.search(r"\b(sleep|schlaf|einschlaf)\w*timer\b", t):
            return "timer", {"in_sekunden": sek, "text": _timer_name(text)}
    # Wecker
    m = re.fullmatch(r"(?:weck(?:e)? mich|(?:stell(?:e)? )?(?:einen |den |mir einen )?wecker(?: stellen)?)(?: (morgen|heute))?"
                     r"(?: frueh)? (?:um|auf|fuer|für) (\d{1,2})(?:(?::| uhr )(\d{2}))?(?: uhr)?(?: (jeden tag|taeglich|werktags|an werktagen))?", t)
    if m:
        h, mi = int(m.group(2)), int(m.group(3) or 0)
        if h <= 23 and mi <= 59:
            wdh = {"jeden tag": "taeglich", "taeglich": "taeglich", "werktags": "werktags", "an werktagen": "werktags"}.get(m.group(4))
            datum = None
            if m.group(1) == "morgen":
                datum = (dt.date.today() + dt.timedelta(days=1)).isoformat()
            return "wecker", {"uhrzeit": f"{h:02d}:{mi:02d}", "datum": datum, "wiederholen": wdh}
    # Erinnerung "erinnere mich in 20 minuten an/daran ..."
    m = re.fullmatch(r"erinner(?:e|n)? mich in (.+?) (?:an|daran|dass|das)\b ?(.*)", t)
    if m:
        sek = _dauer_aus_text(m.group(1))
        if sek:
            return "erinnerung", {"in_sekunden": sek,
                                  "text": _original_rest(text, r"\b(?:Minuten?|Stunden?|Sekunden?)\b (?:an|daran|dass|das)\b ?(.*)$")}
    return None


# ================================================================ Wetter (Open-Meteo, ohne Schluessel)

WETTERCODES = {0: "klar", 1: "ueberwiegend klar", 2: "teils bewoelkt", 3: "bedeckt", 45: "Nebel", 48: "gefrierender Nebel",
               51: "leichter Nieselregen", 53: "Nieselregen", 55: "starker Nieselregen", 56: "gefrierender Nieselregen",
               57: "gefrierender Nieselregen", 61: "leichter Regen", 63: "Regen", 65: "starker Regen",
               66: "gefrierender Regen", 67: "gefrierender Regen", 71: "leichter Schneefall", 73: "Schneefall",
               75: "starker Schneefall", 77: "Schneegriesel", 80: "leichte Regenschauer", 81: "Regenschauer",
               82: "heftige Regenschauer", 85: "Schneeschauer", 86: "starke Schneeschauer", 95: "Gewitter",
               96: "Gewitter mit Hagel", 99: "schweres Gewitter mit Hagel"}
_ORTE = {}


def ort_finden(name, http=requests):
    schluessel = _norm(name)
    if schluessel in _ORTE:
        return _ORTE[schluessel]
    r = http.get("https://geocoding-api.open-meteo.com/v1/search",
                 params={"name": name, "count": 1, "language": "de", "format": "json"}, timeout=15)
    r.raise_for_status()
    treffer = (r.json().get("results") or [])
    if not treffer:
        raise ValueError(f"Den Ort {name} finde ich nicht.")
    t = treffer[0]
    ort = {"name": t["name"], "land": t.get("country", ""), "lat": t["latitude"], "lon": t["longitude"]}
    _ORTE[schluessel] = ort
    return ort


def wetter(ort_name, tage=3, http=requests):
    """Gibt einen kompakten Wetterbericht als Text zurueck (fuer die KI zum Formulieren)."""
    if not (ort_name or "").strip():
        raise ValueError("Fuer welchen Ort? (Tipp: In den Einstellungen einen Wetter-Ort eintragen.)")
    ort = ort_finden(ort_name, http)
    tage = max(1, min(7, int(tage or 3)))
    r = http.get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": ort["lat"], "longitude": ort["lon"], "timezone": "auto", "forecast_days": tage,
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation,relative_humidity_2m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,"
                 "wind_speed_10m_max,sunrise,sunset",
        "hourly": "precipitation_probability", "forecast_hours": 12}, timeout=15)
    r.raise_for_status()
    d = r.json()
    c = d["current"]
    zeilen = [f"Wetter {ort['name']}: jetzt {c['temperature_2m']:.0f} Grad (gefuehlt {c['apparent_temperature']:.0f}), "
              f"{WETTERCODES.get(c['weather_code'], 'unbekannt')}, Wind {c['wind_speed_10m']:.0f} km/h, "
              f"Luftfeuchte {c['relative_humidity_2m']:.0f} Prozent."]
    stunden = d.get("hourly", {}).get("precipitation_probability") or []
    if stunden:
        zeilen.append(f"Regenwahrscheinlichkeit naechste 12 Stunden: hoechstens {max(stunden):.0f} Prozent.")
    tg = d["daily"]
    for i in range(len(tg["time"])):
        tag = dt.date.fromisoformat(tg["time"][i])
        name = "Heute" if i == 0 else "Morgen" if i == 1 else WOCHENTAGE[tag.weekday()]
        zeilen.append(f"{name}: {WETTERCODES.get(tg['weather_code'][i], 'unbekannt')}, {tg['temperature_2m_min'][i]:.0f} bis "
                      f"{tg['temperature_2m_max'][i]:.0f} Grad, Regen {tg['precipitation_probability_max'][i] or 0:.0f} Prozent "
                      f"({tg['precipitation_sum'][i] or 0:.1f} mm), Wind bis {tg['wind_speed_10m_max'][i]:.0f} km/h"
                      + (f", Sonnenuntergang {tg['sunset'][i][11:16]} Uhr" if i == 0 else "") + ".")
    return "\n".join(zeilen)


# ================================================================ Nachrichten (RSS)

STANDARD_FEEDS = {
    "tagesschau": "https://www.tagesschau.de/index~rss2.xml",
    "heise": "https://www.heise.de/rss/heise-atom.xml",
}


def _rss_lesen(inhalt):
    wurzel = ET.fromstring(inhalt)
    artikel = []
    for item in wurzel.iter():
        tag = item.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        felder = {c.tag.split("}")[-1]: (c.text or "").strip() for c in item}
        beschreibung = felder.get("description") or felder.get("summary") or ""
        beschreibung = re.sub(r"<[^>]+>", " ", beschreibung)
        artikel.append({"titel": felder.get("title", "").strip(), "text": re.sub(r"\s+", " ", beschreibung).strip()[:220]})
    return [a for a in artikel if a["titel"]]


def nachrichten(thema="", anzahl=5, quellen=None, http=requests):
    quellen = quellen or STANDARD_FEEDS
    alle = []
    for name, url in quellen.items():
        try:
            r = http.get(url, timeout=15, headers={"User-Agent": "Jarvis"})
            r.raise_for_status()
            alle += [dict(a, quelle=name) for a in _rss_lesen(r.content)]
        except Exception:
            continue
    if not alle:
        raise ValueError("Die Nachrichten sind gerade nicht erreichbar.")
    if thema:
        woerter = [w for w in _norm(thema).split() if len(w) > 2]
        alle = [a for a in alle if any(w in _norm(a["titel"] + " " + a["text"]) for w in woerter)] or []
        if not alle:
            return f"Zu {thema} habe ich in den aktuellen Schlagzeilen nichts gefunden."
    anzahl = max(1, min(10, int(anzahl or 5)))
    return "\n".join(f"- {a['titel']} ({a['quelle']}): {a['text']}" for a in alle[:anzahl])


# ================================================================ Listen und Notizen

GEMEINSAME_LISTEN = ("einkauf",)
_LISTEN_NAMEN = {"einkaufsliste": "einkauf", "einkaufen": "einkauf", "einkauf": "einkauf", "shopping": "einkauf",
                 "todo": "todo", "to do": "todo", "todos": "todo", "aufgaben": "todo", "aufgabenliste": "todo",
                 "erledigen": "todo", "notiz": "notizen", "notizen": "notizen", "merkzettel": "notizen"}


def listen_name(name):
    n = _norm(name).replace("-", " ").replace("liste", "").strip() or _norm(name)
    return _LISTEN_NAMEN.get(n, _LISTEN_NAMEN.get(_norm(name), n or "todo"))


class Listen:
    def __init__(self, pfad):
        self.pfad = Path(pfad)
        self._lock = threading.Lock()

    def _schluessel(self, name, profil):
        n = listen_name(name)
        return n if n in GEMEINSAME_LISTEN or not profil else f"{n}@{profil}"

    def ausfuehren(self, aktion, liste="todo", eintraege=None, profil=None):
        eintraege = [e.strip() for e in (eintraege or []) if e and e.strip()]
        name = listen_name(liste)
        with self._lock:
            daten = _json_laden(self.pfad, {})
            k = self._schluessel(liste, profil)
            inhalt = daten.get(k, [])
            if aktion == "hinzufuegen":
                neu = [e for e in eintraege if _norm(e) not in {_norm(x) for x in inhalt}]
                inhalt += neu
                ergebnis = (f"Auf der Liste {name}: " + ", ".join(neu) + "." if neu else "Steht schon drauf.")
            elif aktion == "entfernen":
                weg = [x for x in inhalt if any(_norm(e) in _norm(x) or _norm(x) in _norm(e) for e in eintraege)]
                inhalt = [x for x in inhalt if x not in weg]
                ergebnis = ("Entfernt: " + ", ".join(weg) + ".") if weg else "Das stand nicht auf der Liste."
            elif aktion == "leeren":
                ergebnis = f"Liste {name} geleert ({len(inhalt)} Eintraege)."
                inhalt = []
            else:
                return (f"Liste {name} ({len(inhalt)}): " + "; ".join(inhalt)) if inhalt else f"Die Liste {name} ist leer."
            daten[k] = inhalt
            _json_speichern(self.pfad, daten)
            return ergebnis

    def offene(self, liste, profil=None):
        return list(_json_laden(self.pfad, {}).get(self._schluessel(liste, profil), []))


# ================================================================ PC-Steuerung

def _ps(befehl, timeout=20):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", befehl], capture_output=True, text=True,
                       timeout=timeout, creationflags=KEIN_FENSTER)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def _lautsprecher():
    from pycaw.pycaw import AudioUtilities

    geraet = AudioUtilities.GetSpeakers()
    lautstaerke = getattr(geraet, "EndpointVolume", None)
    if lautstaerke is None:   # aeltere pycaw-Versionen
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import IAudioEndpointVolume

        schnittstelle = geraet.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        lautstaerke = cast(schnittstelle, POINTER(IAudioEndpointVolume))
    return lautstaerke


def _taste(code, mal=1):
    import ctypes

    for _ in range(mal):
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)


def system_lautstaerke(aktion, wert=None):
    if sys.platform == "darwin":
        import mac

        return mac.lautstaerke(aktion, wert)
    try:
        import comtypes

        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        v = _lautsprecher()
        jetzt = round(v.GetMasterVolumeLevelScalar() * 100)
        if aktion == "stumm":
            v.SetMute(1, None)
            return "Ton aus."
        if aktion == "ton_an":
            v.SetMute(0, None)
            return f"Ton an, Lautstaerke {jetzt} Prozent."
        neu = int(wert) if aktion == "lautstaerke" else jetzt + (int(wert or 10) if aktion == "lauter" else -int(wert or 10))
        neu = max(0, min(100, neu))
        v.SetMute(0, None)
        v.SetMasterVolumeLevelScalar(neu / 100, None)
        return f"Lautstaerke {neu} Prozent."
    except Exception:
        # Ersatz: Medientasten druecken (je Druck etwa 2 Prozent)
        if aktion in ("stumm", "ton_an"):
            _taste(0xAD)
            return "Ton umgeschaltet."
        schritte = max(1, int(wert or 10) // 2)
        if aktion == "lautstaerke":
            _taste(0xAE, 50)
            _taste(0xAF, max(0, min(100, int(wert))) // 2)
            return f"Lautstaerke etwa {int(wert)} Prozent."
        _taste(0xAF if aktion == "lauter" else 0xAE, schritte)
        return "Lauter." if aktion == "lauter" else "Leiser."


def helligkeit(wert=None, aktion="setzen"):
    if sys.platform == "darwin":
        import mac

        return mac.helligkeit(wert, aktion)
    code, aus, fehler = _ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness")
    if code != 0 or not aus:
        return ("Die Helligkeit kann ich nur bei Laptop-Bildschirmen einstellen. "
                "Externe Monitore lassen das ueber Windows meist nicht zu.")
    jetzt = int(aus.split()[0])
    neu = int(wert) if aktion == "setzen" else jetzt + (int(wert or 20) if aktion == "heller" else -int(wert or 20))
    neu = max(0, min(100, neu))
    _ps(f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | Select-Object -First 1) | "
        f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={neu}}}")
    return f"Helligkeit {neu} Prozent."


def energie(aktion):
    """sperren, ruhezustand, herunterfahren, neustarten, abbrechen (Herunterfahren abbrechen), abmelden."""
    if sys.platform == "darwin":
        import mac

        return mac.energie(aktion)
    import ctypes

    if aktion == "sperren":
        ctypes.windll.user32.LockWorkStation()
        return "Gesperrt."
    if aktion == "ruhezustand":
        threading.Timer(3.0, lambda: _ps("Add-Type -AssemblyName System.Windows.Forms; "
                                         "[System.Windows.Forms.Application]::SetSuspendState('Suspend', $false, $false)")).start()
        return "Ich schicke den PC in drei Sekunden in den Energiesparmodus."
    if aktion == "herunterfahren":
        subprocess.run(["shutdown", "/s", "/t", "60", "/c", "Jarvis faehrt den PC in 60 Sekunden herunter."], creationflags=KEIN_FENSTER)
        return "Der PC faehrt in 60 Sekunden herunter. Sag 'Herunterfahren abbrechen', wenn nicht."
    if aktion == "neustarten":
        subprocess.run(["shutdown", "/r", "/t", "60", "/c", "Jarvis startet den PC in 60 Sekunden neu."], creationflags=KEIN_FENSTER)
        return "Der PC startet in 60 Sekunden neu. Sag 'Abbrechen', wenn nicht."
    if aktion == "abbrechen":
        r = subprocess.run(["shutdown", "/a"], creationflags=KEIN_FENSTER)
        return "Abgebrochen." if r.returncode == 0 else "Es war nichts geplant."
    if aktion == "abmelden":
        threading.Timer(2.0, lambda: subprocess.run(["shutdown", "/l"], creationflags=KEIN_FENSTER)).start()
        return "Ich melde dich ab."
    return f"Die Aktion {aktion} kenne ich nicht."


def _echtes_laufwerk(teil):
    """Nur normale Laufwerke (Windows: C:, D: ...) - keine Netz-, Wechsel- oder Systempseudolaufwerke."""
    if sys.platform == "win32":
        return "fixed" in (teil.opts or "") or re.fullmatch(r"[A-Za-z]:\\?", teil.mountpoint or "") is not None
    return teil.mountpoint == "/" or teil.mountpoint.startswith(("/home", "/mnt/data"))


def systemstatus():
    zeilen = []
    try:
        import psutil

        zeilen.append(f"CPU-Auslastung {psutil.cpu_percent(interval=0.5):.0f} Prozent, {psutil.cpu_count()} Kerne.")
        ram = psutil.virtual_memory()
        zeilen.append(f"Arbeitsspeicher {ram.percent:.0f} Prozent belegt ({ram.used / 2**30:.1f} von {ram.total / 2**30:.1f} GB).")
        for teil in psutil.disk_partitions(all=False):
            if "cdrom" in teil.opts or not teil.fstype or not _echtes_laufwerk(teil):
                continue
            try:
                n = psutil.disk_usage(teil.mountpoint)
            except Exception:
                continue
            warnung = " - fast voll!" if n.percent >= 90 else ""
            zeilen.append(f"Laufwerk {teil.mountpoint}: {n.free / 2**30:.0f} GB frei von {n.total / 2**30:.0f} GB{warnung}.")
        akku = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        if akku:
            zeilen.append(f"Akku {akku.percent:.0f} Prozent{' (laedt)' if akku.power_plugged else ''}.")
        laufzeit = time.time() - psutil.boot_time()
        zeilen.append(f"PC laeuft seit {dauer_sprechen(laufzeit - laufzeit % 60)}.")
    except ImportError:
        zeilen.append("Systemwerte nicht verfuegbar (psutil fehlt).")
    temperaturen = temperaturen_lesen()
    zeilen.append(temperaturen or "Temperaturen: nur mit dem Programm LibreHardwareMonitor (muss laufen) verfuegbar.")
    return "\n".join(zeilen)


def temperaturen_lesen():
    if sys.platform != "win32":
        return ""
    code, aus, _ = _ps("Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor -ErrorAction Stop | "
                       "Where-Object { $_.SensorType -eq 'Temperature' } | "
                       "ForEach-Object { $_.Name + '|' + $_.Parent + '|' + [math]::Round($_.Value) }", timeout=15)
    if code != 0 or not aus:
        return ""
    wichtig = []
    for zeile in aus.splitlines():
        teile = zeile.split("|")
        if len(teile) == 3 and re.search(r"package|core \(tctl|tdie|gpu core|gpu hot spot|cpu total", teile[0], re.I):
            art = "GPU" if "gpu" in (teile[1] + teile[0]).lower() else "CPU"
            wichtig.append(f"{art} {teile[0]}: {teile[2]} Grad")
    return ("Temperaturen: " + ", ".join(wichtig[:4]) + ".") if wichtig else ""


def speicher_warnung():
    """Fuer eine Meldung beim Start: Laufwerke mit weniger als 10 Prozent frei."""
    try:
        import psutil

        voll = []
        for teil in psutil.disk_partitions(all=False):
            if "cdrom" in teil.opts or not teil.fstype or not _echtes_laufwerk(teil):
                continue
            try:
                n = psutil.disk_usage(teil.mountpoint)
            except Exception:
                continue
            if n.percent >= 90:
                voll.append(f"{teil.mountpoint} ({n.free / 2**30:.0f} GB frei)")
        return ("Laufwerk fast voll: " + ", ".join(voll)) if voll else ""
    except Exception:
        return ""


# ================================================================ Dolmetscher

SPRACHEN = {
    "en": ("Englisch", "en-US", "en-GB-RyanNeural"), "fr": ("Franzoesisch", "fr-FR", "fr-FR-HenriNeural"),
    "es": ("Spanisch", "es-ES", "es-ES-AlvaroNeural"), "it": ("Italienisch", "it-IT", "it-IT-DiegoNeural"),
    "tr": ("Tuerkisch", "tr-TR", "tr-TR-AhmetNeural"), "pl": ("Polnisch", "pl-PL", "pl-PL-MarekNeural"),
    "ru": ("Russisch", "ru-RU", "ru-RU-DmitryNeural"), "nl": ("Niederlaendisch", "nl-NL", "nl-NL-MaartenNeural"),
    "pt": ("Portugiesisch", "pt-PT", "pt-PT-DuarteNeural"), "uk": ("Ukrainisch", "uk-UA", "uk-UA-OstapNeural"),
    "ar": ("Arabisch", "ar-SA", "ar-SA-HamedNeural"), "el": ("Griechisch", "el-GR", "el-GR-NestorasNeural"),
    "hr": ("Kroatisch", "hr-HR", "hr-HR-SreckoNeural"), "cs": ("Tschechisch", "cs-CZ", "cs-CZ-AntoninNeural"),
    "ro": ("Rumaenisch", "ro-RO", "ro-RO-EmilNeural"), "ja": ("Japanisch", "ja-JP", "ja-JP-KeitaNeural"),
    "zh": ("Chinesisch", "zh-CN", "zh-CN-YunxiNeural"), "vi": ("Vietnamesisch", "vi-VN", "vi-VN-NamMinhNeural"),
    "th": ("Thailaendisch", "th-TH", "th-TH-NiwatNeural"),
}


def sprache_finden(text):
    t = _norm(text)
    if t in SPRACHEN:
        return t
    for code, (name, _, _) in SPRACHEN.items():
        n = _norm(name)
        if t and (t in n or n.startswith(t[:5])):
            return code
    return None


def dolmetscher_system(code):
    name = SPRACHEN[code][0]
    return (f"Du bist ein Simultandolmetscher zwischen Deutsch und {name}. Ist der Text Deutsch, uebersetze ihn ins "
            f"{name}e. Ist er {name}, uebersetze ihn ins Deutsche. Gib NUR die Uebersetzung aus - ohne Anfuehrungszeichen, "
            "Erklaerungen oder Zusaetze. Erste Zeile: der Sprachcode der Uebersetzung ('de' oder "
            f"'{code}'), zweite Zeile: die Uebersetzung. Sinngemaess, natuerlich und gesprochen klingend uebersetzen.")


def dolmetscher_antwort_lesen(text, code):
    zeilen = [z.strip() for z in (text or "").strip().splitlines() if z.strip()]
    if not zeilen:
        return None, ""
    erste = zeilen[0].lower().strip(" :'\"")
    if erste in ("de", code) and len(zeilen) > 1:
        return erste, " ".join(zeilen[1:]).strip()
    return None, " ".join(zeilen)
