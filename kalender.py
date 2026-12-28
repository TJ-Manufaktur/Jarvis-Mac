"""Kalender fuer Jarvis: Google Kalender und Apple/iCloud.

Drei Wege, alle nur lokal gespeichert und pro Stimmprofil getrennt:
- Google mit Anmeldung (OAuth fuer Desktop-Apps, PKCE, Rueckmeldung an 127.0.0.1): lesen und eintragen.
  Dafuer braucht es einmal eine Zugangsdatei (client_secret_....json) aus einem eigenen Google-Cloud-Projekt.
- Geheime iCal-Adresse (Google, Outlook, ... "Geheime Adresse im iCal-Format"): nur lesen, ohne Google-Projekt.
- Apple/iCloud ueber CalDAV mit einem App-spezifischen Passwort (appleid.apple.com): lesen und eintragen.
- Home Assistant: die Kalender-Entitaeten, die zum gerade sprechenden Profil gehoeren (lesen und eintragen).

Token, Passwoerter und geheime Adressen gehen nie an die KI, in den Chat oder in Logs.
Unter Windows wird das App-Passwort zusaetzlich mit DPAPI (an das Windows-Konto gebunden) verschluesselt.
"""

import base64
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests

GOOGLE_API = "https://www.googleapis.com/calendar/v3"
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
GOOGLE_SCOPES = ("https://www.googleapis.com/auth/calendar.events "
                 "https://www.googleapis.com/auth/calendar.calendarlist.readonly")
APPLE_SERVER = "https://caldav.icloud.com/"

ZUGANG_DATEI = "kalender_zugang.json"
TOKEN_DATEI = "kalender_google_token.json"
CLIENT_DATEI = "google_client.json"

NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav"}
TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


class KalenderFehler(Exception):
    """Fehler mit einer Meldung, die man dem Nutzer direkt sagen kann."""


def _norm(text):
    t = (text or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def lokal():
    return dt.datetime.now().astimezone().tzinfo


# ---------------------------------------------------------------- Geheimnisse schuetzen (Windows: DPAPI)

def _dpapi(daten, verschluesseln):
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    puffer = ctypes.create_string_buffer(daten, len(daten))
    ein, aus = BLOB(len(daten), ctypes.cast(puffer, ctypes.POINTER(ctypes.c_char))), BLOB()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    funktion = crypt32.CryptProtectData if verschluesseln else crypt32.CryptUnprotectData
    if not funktion(ctypes.byref(ein), None, None, None, None, 0x1, ctypes.byref(aus)):   # 0x1 = keine Rueckfragen
        raise OSError("DPAPI fehlgeschlagen")
    try:
        return ctypes.string_at(aus.pbData, aus.cbData)
    finally:
        kernel32.LocalFree(aus.pbData)


def schuetzen(text):
    roh = (text or "").encode("utf-8")
    if sys.platform == "darwin":
        import mac

        kennung = mac.schluesselbund_speichern(text or "")
        if kennung:
            return "keychain:" + kennung
    if sys.platform == "win32":
        try:
            return "dpapi:" + base64.b64encode(_dpapi(roh, True)).decode()
        except Exception:
            pass
    return "b64:" + base64.b64encode(roh).decode()


def entschuetzen(wert):
    art, _, daten = (wert or "").partition(":")
    if art == "keychain":
        import mac

        return mac.schluesselbund_lesen(daten)
    roh = base64.b64decode(daten or "")
    if art == "dpapi":
        roh = _dpapi(roh, False)
    return roh.decode("utf-8")


# ---------------------------------------------------------------- Google-Zugangsdatei

def google_client_lesen(inhalt):
    """Liest die von Google heruntergeladene JSON (Typ Desktop-App). Gibt {'client_id','client_secret'} zurueck."""
    try:
        daten = json.loads(inhalt) if isinstance(inhalt, (str, bytes)) else inhalt
    except ValueError:
        raise KalenderFehler("Die Datei ist keine gueltige Google-Zugangsdatei (JSON).")
    if not isinstance(daten, dict):
        raise KalenderFehler("Die Datei ist keine gueltige Google-Zugangsdatei.")
    if "web" in daten and "installed" not in daten:
        raise KalenderFehler("Das ist eine Zugangsdatei fuer eine Webanwendung. Bitte bei Google einen Client vom Typ "
                             "'Desktop-App' anlegen und dessen JSON herunterladen.")
    teil = daten.get("installed") or daten
    cid, geheim = str(teil.get("client_id") or ""), str(teil.get("client_secret") or "")
    if not cid.endswith(".apps.googleusercontent.com") or not geheim:
        raise KalenderFehler("In der Datei fehlen Client-ID oder Client-Secret. Bitte die JSON des Desktop-Clients "
                             "aus der Google Cloud Console verwenden.")
    return {"client_id": cid, "client_secret": geheim}


# ---------------------------------------------------------------- Zeiten

def zeit_lesen(text):
    """'2026-12-27T15:00' -> datetime (lokal), '2026-12-27' -> date. Ohne Zeitzone gilt die Zeit auf diesem PC."""
    text = (text or "").strip().replace(" ", "T")
    if not text:
        raise KalenderFehler("Es fehlt eine Zeitangabe.")
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return dt.date.fromisoformat(text)
        wert = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise KalenderFehler(f"Die Zeitangabe '{text}' verstehe ich nicht (erwartet z. B. 2026-12-27T15:00).")
    return wert.astimezone() if wert.tzinfo is None else wert.astimezone(lokal())


def _als_zeit(wert):
    """Datum/Zeit aus iCalendar oder Google in lokale Zeit bringen. Ganztags bleibt ein date."""
    if isinstance(wert, dt.datetime):
        return wert.astimezone() if wert.tzinfo is None else wert.astimezone(lokal())
    return wert


def _sortier(wert):
    if isinstance(wert, dt.datetime):
        return wert
    return dt.datetime(wert.year, wert.month, wert.day).astimezone()


def _tag(wert):
    return f"{TAGE[wert.weekday()]} {wert:%d.%m.}"


def termin_text(t):
    s, e = t["start"], t["ende"]
    if t["ganztags"]:
        letzter = (e - dt.timedelta(days=1)) if isinstance(e, dt.date) and e > s else s
        zeit = f"{_tag(s)} ganztags" + (f" bis {_tag(letzter)}" if letzter != s else "")
    else:
        zeit = f"{_tag(s)} {s:%H:%M}" + (f"-{e:%H:%M}" if e.date() == s.date() else f" bis {_tag(e)} {e:%H:%M}")
    ort = f" ({t['ort']})" if t.get("ort") else ""
    return f"{zeit} {t['titel']}{ort} [{t['kalender']}]"


def _utc(wert):
    return wert.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


# ---------------------------------------------------------------- iCalendar auswerten

def ics_termine(text, von, bis, quelle, kalender, ref=None):
    import icalendar
    import recurring_ical_events

    try:
        cal = icalendar.Calendar.from_ical(text)
    except Exception as e:
        raise KalenderFehler(f"Kalenderdaten von {kalender} sind fehlerhaft ({type(e).__name__}).")
    serien_uids = {str(k.get("UID")) for k in cal.walk("VEVENT")
                   if k.get("RRULE") or k.get("RDATE") or k.get("RECURRENCE-ID") is not None}
    ergebnis = []
    for ev in recurring_ical_events.of(cal).between(von, bis):
        if str(ev.get("STATUS", "")).upper() == "CANCELLED":
            continue
        start = ev.get("DTSTART")
        if start is None:
            continue
        s = _als_zeit(start.dt)
        if ev.get("DTEND") is not None:
            e = _als_zeit(ev.get("DTEND").dt)
        elif ev.get("DURATION") is not None:
            e = s + ev.get("DURATION").dt
        else:
            e = s + dt.timedelta(days=1) if not isinstance(s, dt.datetime) else s
        ganz = not isinstance(s, dt.datetime)
        if ganz and isinstance(e, dt.datetime):
            e = e.date()
        uid = str(ev.get("UID") or "")
        ergebnis.append({"titel": str(ev.get("SUMMARY") or "(ohne Titel)"), "start": s, "ende": e, "ganztags": ganz,
                         "ort": str(ev.get("LOCATION") or ""), "kalender": kalender, "quelle": quelle, "uid": uid,
                         "serie": uid in serien_uids, "ref": ref})
    return ergebnis


class Kalender:
    def __init__(self, ordner, client_pfad, sitzung=None, ha=None):
        """ha: Funktion, die (Adresse, Token) von Home Assistant liefert (oder leere Werte)."""
        self.ha = ha or (lambda: ("", ""))
        self.ordner = Path(ordner)
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.client_pfad = Path(client_pfad)
        self.http = sitzung or requests.Session()
        self._lock = threading.RLock()
        self._cache = {}
        self._letzte = {}
        self._apple_kal = None
        self._google_kal = None
        self._ha_info = None

    # ------------------------------------------------------------ Speicher
    @property
    def zugang_pfad(self):
        return self.ordner / ZUGANG_DATEI

    @property
    def token_pfad(self):
        return self.ordner / TOKEN_DATEI

    def _laden(self, pfad, standard):
        try:
            return json.loads(Path(pfad).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return standard

    def _speichern(self, pfad, daten):
        tmp = Path(str(pfad) + ".tmp")
        tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, pfad)

    def _zugang(self):
        z = self._laden(self.zugang_pfad, {})
        z.setdefault("ical", [])
        z.setdefault("apple", {})
        z.setdefault("ha", [])
        return z

    def standard_lesen(self):
        return self._zugang().get("standard", "")

    def standard_setzen(self, name):
        z = self._zugang()
        z["standard"] = name or ""
        self._speichern(self.zugang_pfad, z)

    @property
    def eingerichtet(self):
        z = self._zugang()
        return self.google_verbunden or self.apple_eingerichtet or bool(z["ical"]) or bool(z["ha"])

    def zustand(self):
        teile = []
        if self.google_verbunden:
            teile.append("Google: angemeldet")
        elif self.google_client():
            teile.append("Google: Zugangsdatei geladen, noch nicht angemeldet")
        ical = [q["name"] for q in self._zugang()["ical"]]
        if ical:
            teile.append("iCal (nur lesen): " + ", ".join(ical))
        if self.apple_eingerichtet:
            teile.append("Apple: " + self._zugang()["apple"].get("benutzer", ""))
        if self._zugang()["ha"]:
            teile.append("Home Assistant: " + ", ".join(self._zugang()["ha"]))
        return "\n".join(teile) or "Noch kein Kalender eingerichtet."

    # ------------------------------------------------------------ iCal-Adressen (nur lesen)
    def _ical_laden(self, url, frisch=False):
        with self._lock:
            alt = self._cache.get(url)
            if alt and not frisch and time.time() - alt[0] < 300:
                return alt[1]
        try:
            r = self.http.get(url, timeout=20)
        except requests.exceptions.RequestException:
            raise KalenderFehler("Der Kalender ist gerade nicht erreichbar.")
        if r.status_code in (401, 403, 404):
            raise KalenderFehler("Die Kalender-Adresse ist ungueltig oder nicht mehr freigegeben.")
        if r.status_code != 200 or b"BEGIN:VCALENDAR" not in r.content[:2000]:
            raise KalenderFehler(f"Unter der Adresse liegt kein Kalender (Antwort {r.status_code}).")
        with self._lock:
            self._cache[url] = (time.time(), r.content)
        return r.content

    def ical_hinzufuegen(self, url, name=""):
        url = (url or "").strip()
        if url.lower().startswith("webcal://"):
            url = "https://" + url[9:]
        if not url.lower().startswith("https://"):
            raise KalenderFehler("Die Adresse muss mit https:// oder webcal:// beginnen.")
        daten = self._ical_laden(url, frisch=True)
        z = self._zugang()
        if any(q["url"] == url for q in z["ical"]):
            raise KalenderFehler("Diese Adresse ist schon eingetragen.")
        if not name:
            treffer = re.search(rb"X-WR-CALNAME:(.+)", daten)
            name = treffer.group(1).decode("utf-8", "replace").strip() if treffer else ""
        name = name or f"Kalender {len(z['ical']) + 1}"
        z["ical"].append({"name": name, "url": url})
        self._speichern(self.zugang_pfad, z)
        return name

    def ical_namen(self):
        return [q["name"] for q in self._zugang()["ical"]]

    def ical_entfernen(self):
        z = self._zugang()
        z["ical"] = []
        self._speichern(self.zugang_pfad, z)
        self._cache.clear()

    def _ical_termine(self, von, bis):
        ergebnis = []
        for q in self._zugang()["ical"]:
            ergebnis += ics_termine(self._ical_laden(q["url"]), von, bis, "ical", q["name"])
        return ergebnis

    # ------------------------------------------------------------ Apple / CalDAV
    @property
    def apple_eingerichtet(self):
        a = self._zugang()["apple"]
        return bool(a.get("benutzer") and a.get("passwort"))

    def _apple_auth(self):
        a = self._zugang()["apple"]
        try:
            return a["benutzer"], entschuetzen(a["passwort"]), a.get("server") or APPLE_SERVER
        except Exception:
            raise KalenderFehler("Das Apple-Passwort laesst sich auf diesem Windows-Konto nicht lesen. "
                                 "Bitte Apple in den Kalender-Einstellungen neu verbinden.")

    def _dav(self, methode, url, auth, body=None, tiefe=None, kopf=None):
        """WebDAV-Anfrage. Weiterleitungen folgt Jarvis selbst, damit die Anmeldung nur an denselben Anbieter geht."""
        kopf = dict(kopf or {})
        if body is not None:
            kopf.setdefault("Content-Type", "application/xml; charset=utf-8")
        if tiefe is not None:
            kopf["Depth"] = str(tiefe)
        start_host = urllib.parse.urlparse(url).hostname or ""
        for _ in range(5):
            try:
                r = self.http.request(methode, url, auth=auth, data=body.encode("utf-8") if isinstance(body, str) else body,
                                      headers=kopf, timeout=25, allow_redirects=False)
            except requests.exceptions.RequestException:
                raise KalenderFehler("Der Apple-Kalender ist gerade nicht erreichbar.")
            if r.status_code in (301, 302, 307, 308) and r.headers.get("Location"):
                neu = urllib.parse.urljoin(url, r.headers["Location"])
                host = urllib.parse.urlparse(neu).hostname or ""
                gleich = host == start_host or (host.endswith(".icloud.com") and start_host.endswith("icloud.com"))
                if not neu.startswith("https://") or not gleich:
                    raise KalenderFehler("Der Kalender-Server leitet an eine fremde Adresse weiter, das lasse ich nicht zu.")
                url = neu
                continue
            if r.status_code == 401:
                raise KalenderFehler("Apple hat die Anmeldung abgelehnt. Bitte Apple-ID und App-spezifisches Passwort "
                                     "pruefen (nicht das normale Apple-Passwort).")
            r.url_final = url
            return r
        raise KalenderFehler("Zu viele Weiterleitungen beim Kalender-Server.")

    @staticmethod
    def _xml(r):
        try:
            return ET.fromstring(r.content)
        except ET.ParseError:
            raise KalenderFehler("Der Kalender-Server hat unverstaendlich geantwortet.")

    def _apple_kalender(self, auth=None, server=None):
        if self._apple_kal is not None and auth is None:
            return self._apple_kal
        if auth is None:
            benutzer, passwort, server = self._apple_auth()
            auth = (benutzer, passwort)
        r = self._dav("PROPFIND", server, auth, tiefe=0, body=(
            '<d:propfind xmlns:d="DAV:"><d:prop><d:current-user-principal/></d:prop></d:propfind>'))
        if r.status_code != 207:
            raise KalenderFehler(f"Der Kalender-Server antwortet nicht wie erwartet ({r.status_code}).")
        href = self._xml(r).find(".//d:current-user-principal/d:href", NS)
        if href is None or not (href.text or "").strip():
            raise KalenderFehler("Das Apple-Konto wurde nicht gefunden.")
        principal = urllib.parse.urljoin(r.url_final, href.text.strip())
        r = self._dav("PROPFIND", principal, auth, tiefe=0, body=(
            '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-home-set/>'
            '</d:prop></d:propfind>'))
        href = self._xml(r).find(".//c:calendar-home-set/d:href", NS)
        if href is None:
            raise KalenderFehler("Im Apple-Konto wurde kein Kalender gefunden.")
        heim = urllib.parse.urljoin(r.url_final, href.text.strip())
        r = self._dav("PROPFIND", heim, auth, tiefe=1, body=(
            '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:displayname/>'
            '<d:resourcetype/><c:supported-calendar-component-set/></d:prop></d:propfind>'))
        liste = []
        for antwort in self._xml(r).findall("d:response", NS):
            typ = antwort.find(".//d:resourcetype", NS)
            if typ is None or typ.find("c:calendar", NS) is None:
                continue
            arten = [k.get("name", "").upper() for k in antwort.findall(".//c:supported-calendar-component-set/c:comp", NS)]
            if arten and "VEVENT" not in arten:
                continue          # z. B. Erinnerungen
            name = (antwort.findtext(".//d:displayname", default="", namespaces=NS) or "").strip()
            url = urllib.parse.urljoin(r.url_final, antwort.findtext("d:href", default="", namespaces=NS).strip())
            liste.append({"name": name or "Kalender", "url": url if url.endswith("/") else url + "/"})
        self._apple_kal = liste
        return liste

    def apple_verbinden(self, benutzer, passwort, server=APPLE_SERVER):
        benutzer, passwort = (benutzer or "").strip(), re.sub(r"\s+", "", passwort or "")
        if not benutzer or not passwort:
            raise KalenderFehler("Bitte Apple-ID (E-Mail) und App-spezifisches Passwort eingeben.")
        self._apple_kal = None
        liste = self._apple_kalender(auth=(benutzer, passwort), server=server)
        z = self._zugang()
        z["apple"] = {"benutzer": benutzer, "passwort": schuetzen(passwort), "server": server}
        self._speichern(self.zugang_pfad, z)
        return [k["name"] for k in liste]

    def apple_trennen(self):
        z = self._zugang()
        z["apple"] = {}
        self._speichern(self.zugang_pfad, z)
        self._apple_kal = None

    def _apple_termine(self, von, bis):
        benutzer, passwort, _ = self._apple_auth()
        ergebnis = []
        for k in self._apple_kalender():
            body = ('<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:getetag/>'
                    '<c:calendar-data/></d:prop><c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">'
                    f'<c:time-range start="{_utc(von)}" end="{_utc(bis)}"/></c:comp-filter></c:comp-filter></c:filter>'
                    '</c:calendar-query>')
            r = self._dav("REPORT", k["url"], (benutzer, passwort), body=body, tiefe=1)
            if r.status_code != 207:
                raise KalenderFehler(f"Der Apple-Kalender '{k['name']}' antwortet nicht ({r.status_code}).")
            for antwort in self._xml(r).findall("d:response", NS):
                daten = antwort.findtext(".//c:calendar-data", default="", namespaces=NS)
                if not daten.strip():
                    continue
                ref = {"href": urllib.parse.urljoin(r.url_final, antwort.findtext("d:href", default="", namespaces=NS).strip()),
                       "etag": antwort.findtext(".//d:getetag", default="", namespaces=NS), "ics": daten}
                ergebnis += ics_termine(daten, von, bis, "apple", k["name"], ref)
        return ergebnis

    # ------------------------------------------------------------ Home Assistant
    def _ha_anfrage(self, methode, pfad, params=None, json_daten=None):
        url, token = self.ha()
        if not url or not token:
            raise KalenderFehler("Home Assistant ist nicht eingerichtet (Adresse und Token unter Einstellungen > Dienste).")
        try:
            r = self.http.request(methode, url.rstrip("/") + pfad, headers={"Authorization": f"Bearer {token}"},
                                  params=params, json=json_daten, timeout=15)
        except requests.exceptions.RequestException:
            raise KalenderFehler("Home Assistant ist gerade nicht erreichbar.")
        if r.status_code == 401:
            raise KalenderFehler("Home Assistant hat den Token abgelehnt.")
        if r.status_code >= 400:
            raise KalenderFehler(f"Home Assistant meldet einen Fehler ({r.status_code}).")
        return r.json() if r.content else {}

    @property
    def ha_moeglich(self):
        url, token = self.ha()
        return bool(url and token)

    def ha_alle(self):
        """Alle Kalender in Home Assistant: [(entity_id, Name)]."""
        return [(k["entity_id"], k.get("name") or k["entity_id"]) for k in self._ha_anfrage("GET", "/api/calendars")]

    def ha_auswahl(self):
        return list(self._zugang()["ha"])

    def ha_auswahl_setzen(self, entitaeten):
        z = self._zugang()
        z["ha"] = [e for e in entitaeten if str(e).startswith("calendar.")]
        self._speichern(self.zugang_pfad, z)
        self._ha_info = None

    def _ha_kalender(self):
        """Ausgewaehlte HA-Kalender mit Name und ob man eintragen darf (supported_features, Bit 1)."""
        if self._ha_info and time.time() - self._ha_info[0] < 600:
            return self._ha_info[1]
        liste = []
        for e in self.ha_auswahl():
            try:
                zustand = self._ha_anfrage("GET", f"/api/states/{e}")
            except KalenderFehler as f:
                if "Fehler (404)" in str(f):
                    continue                      # Kalender gibt es in HA nicht mehr
                raise
            attr = zustand.get("attributes", {})
            liste.append({"id": e, "name": attr.get("friendly_name") or e,
                          "schreiben": bool(int(attr.get("supported_features") or 0) & 1)})
        self._ha_info = (time.time(), liste)
        return liste

    def _ha_termine(self, von, bis):
        ergebnis = []
        for k in self._ha_kalender():
            for ev in self._ha_anfrage("GET", f"/api/calendars/{k['id']}",
                                       params={"start": von.isoformat(), "end": bis.isoformat()}):
                start, ende = ev.get("start") or {}, ev.get("end") or {}
                ganz = "date" in start and "dateTime" not in start
                if ganz:
                    s = dt.date.fromisoformat(start["date"])
                    e = dt.date.fromisoformat(ende.get("date") or start["date"])
                else:
                    s = zeit_lesen(start.get("dateTime", ""))
                    e = zeit_lesen(ende.get("dateTime") or start["dateTime"])
                ergebnis.append({"titel": ev.get("summary") or "(ohne Titel)", "start": s, "ende": e, "ganztags": ganz,
                                 "ort": ev.get("location") or "", "kalender": k["name"], "quelle": "ha",
                                 "uid": ev.get("uid") or "", "serie": bool(ev.get("rrule") or ev.get("recurrence_id")),
                                 "ref": {"entity": k["id"]}})
        return ergebnis

    # ------------------------------------------------------------ Google
    def google_client(self):
        try:
            return google_client_lesen(self.client_pfad.read_text(encoding="utf-8"))
        except (OSError, KalenderFehler):
            return None

    @property
    def google_verbunden(self):
        return bool(self._laden(self.token_pfad, {}).get("refresh_token")) and bool(self.google_client())

    def google_verbinden(self, browser_oeffnen, zeitlimit=180):
        client = self.google_client()
        if not client:
            raise KalenderFehler("Es ist noch keine Google-Zugangsdatei geladen.")
        verifier = secrets.token_urlsafe(64)[:100]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        state = secrets.token_urlsafe(16)
        ergebnis = {}

        class Antwort(BaseHTTPRequestHandler):
            def do_GET(self):
                teile = urllib.parse.urlparse(self.path)
                if teile.path != "/":
                    self.send_response(404)
                    self.end_headers()
                    return
                werte = urllib.parse.parse_qs(teile.query)
                for k in ("code", "state", "error"):
                    ergebnis[k] = (werte.get(k) or [None])[0]
                ok = ergebnis["code"] and ergebnis["state"] == state
                text = ("Jarvis ist jetzt mit deinem Google Kalender verbunden. Du kannst dieses Fenster schliessen." if ok
                        else "Die Verbindung mit Google hat nicht geklappt. Bitte in Jarvis erneut versuchen.")
                inhalt = (f"<html><meta charset='utf-8'><body style='font-family:sans-serif;background:#0b1620;"
                          f"color:#9fe6ff;padding:40px'><h2>{text}</h2></body></html>").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(inhalt)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Antwort)
        server.timeout = 1
        redirect = f"http://127.0.0.1:{server.server_address[1]}/"
        url = GOOGLE_AUTH + "?" + urllib.parse.urlencode({
            "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": GOOGLE_SCOPES,
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
            "access_type": "offline", "prompt": "consent"})
        ende = time.time() + zeitlimit
        try:
            browser_oeffnen(url)
            while time.time() < ende and "state" not in ergebnis:
                server.handle_request()
        finally:
            server.server_close()
        if "state" not in ergebnis:
            raise KalenderFehler("Keine Rueckmeldung von Google erhalten (Zeit abgelaufen).")
        if ergebnis.get("error"):
            raise KalenderFehler(f"Google-Anmeldung abgebrochen ({ergebnis['error']}).")
        if ergebnis.get("state") != state or not ergebnis.get("code"):
            raise KalenderFehler("Die Rueckmeldung von Google war ungueltig. Bitte erneut anmelden.")
        r = self.http.post(GOOGLE_TOKEN, data={
            "code": ergebnis["code"], "client_id": client["client_id"], "client_secret": client["client_secret"],
            "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier}, timeout=20)
        if r.status_code != 200:
            raise KalenderFehler(f"Google hat die Anmeldung abgelehnt ({r.status_code}).")
        daten = r.json()
        erteilt = set((daten.get("scope") or "").split())
        if "https://www.googleapis.com/auth/calendar.events" not in erteilt:
            raise KalenderFehler("Bei der Anmeldung wurde der Zugriff auf den Kalender nicht erlaubt. Bitte erneut anmelden "
                                 "und das Haekchen fuer den Kalender setzen.")
        if not daten.get("refresh_token"):
            raise KalenderFehler("Google hat keinen dauerhaften Zugang erteilt. Bitte abmelden und erneut anmelden.")
        self._token_speichern(daten)
        self._google_kal = None

    def _token_speichern(self, daten):
        alt = self._laden(self.token_pfad, {})
        neu = {"access_token": daten["access_token"], "ablauf": time.time() + int(daten.get("expires_in", 3600)) - 60,
               "refresh_token": daten.get("refresh_token") or alt.get("refresh_token")}
        self._speichern(self.token_pfad, neu)

    def google_trennen(self):
        token = self._laden(self.token_pfad, {})
        if token.get("refresh_token"):
            try:
                self.http.post(GOOGLE_REVOKE, data={"token": token["refresh_token"]}, timeout=10)
            except requests.exceptions.RequestException:
                pass
        try:
            self.token_pfad.unlink()
        except OSError:
            pass
        self._google_kal = None

    def _google_zugang(self, erneuern=False):
        with self._lock:
            token = self._laden(self.token_pfad, {})
            client = self.google_client()
            if not token.get("refresh_token") or not client:
                raise KalenderFehler("Google Kalender ist nicht angemeldet.")
            if not erneuern and token.get("access_token") and time.time() < token.get("ablauf", 0):
                return token["access_token"]
            r = self.http.post(GOOGLE_TOKEN, data={
                "client_id": client["client_id"], "client_secret": client["client_secret"],
                "refresh_token": token["refresh_token"], "grant_type": "refresh_token"}, timeout=20)
            if r.status_code in (400, 401):
                try:
                    self.token_pfad.unlink()
                except OSError:
                    pass
                raise KalenderFehler("Die Google-Anmeldung ist abgelaufen oder wurde widerrufen. Bitte in den "
                                     "Kalender-Einstellungen neu anmelden.")
            if r.status_code != 200:
                raise KalenderFehler(f"Google ist gerade nicht erreichbar ({r.status_code}).")
            self._token_speichern(r.json())
            return self._laden(self.token_pfad, {})["access_token"]

    def _g(self, methode, pfad, params=None, json_daten=None):
        for versuch in range(2):
            kopf = {"Authorization": f"Bearer {self._google_zugang(erneuern=versuch > 0)}"}
            try:
                r = self.http.request(methode, GOOGLE_API + pfad, headers=kopf, params=params, json=json_daten, timeout=20)
            except requests.exceptions.RequestException:
                raise KalenderFehler("Google Kalender ist gerade nicht erreichbar.")
            if r.status_code == 401 and versuch == 0:
                continue
            if r.status_code == 403:
                raise KalenderFehler("Google verweigert den Zugriff. Ist im Google-Cloud-Projekt die 'Google Calendar API' "
                                     "aktiviert?")
            if r.status_code == 404:
                raise KalenderFehler("Den Termin oder Kalender gibt es bei Google nicht mehr.")
            if r.status_code >= 400:
                raise KalenderFehler(f"Google Kalender meldet einen Fehler ({r.status_code}).")
            return r.json() if r.content else {}
        raise KalenderFehler("Die Google-Anmeldung ist abgelaufen. Bitte neu anmelden.")

    def _google_kalender(self):
        if self._google_kal and time.time() - self._google_kal[0] < 600:
            return self._google_kal[1]
        liste = []
        for k in self._g("GET", "/users/me/calendarList", params={"minAccessRole": "reader", "maxResults": 100}).get("items", []):
            if k.get("hidden") or not (k.get("selected") or k.get("primary")):
                continue
            liste.append({"id": k["id"], "name": k.get("summaryOverride") or k.get("summary") or k["id"],
                          "schreiben": k.get("accessRole") in ("owner", "writer"), "primaer": bool(k.get("primary"))})
        self._google_kal = (time.time(), liste)
        return liste

    def _google_termine(self, von, bis):
        ergebnis = []
        for k in self._google_kalender():
            daten = self._g("GET", f"/calendars/{urllib.parse.quote(k['id'], safe='')}/events", params={
                "timeMin": von.isoformat(), "timeMax": bis.isoformat(), "singleEvents": "true", "orderBy": "startTime",
                "maxResults": 250})
            for ev in daten.get("items", []):
                if ev.get("status") == "cancelled" or "start" not in ev:
                    continue
                ganz = "date" in ev["start"]
                if ganz:
                    s = dt.date.fromisoformat(ev["start"]["date"])
                    e = dt.date.fromisoformat(ev.get("end", {}).get("date") or ev["start"]["date"])
                else:
                    s = zeit_lesen(ev["start"]["dateTime"])
                    e = zeit_lesen(ev.get("end", {}).get("dateTime") or ev["start"]["dateTime"])
                ergebnis.append({"titel": ev.get("summary") or "(ohne Titel)", "start": s, "ende": e, "ganztags": ganz,
                                 "ort": ev.get("location") or "", "kalender": k["name"], "quelle": "google",
                                 "uid": ev.get("iCalUID") or ev.get("id"), "serie": bool(ev.get("recurringEventId")),
                                 "ref": {"kal": k["id"], "id": ev["id"], "schreiben": k["schreiben"]}})
        return ergebnis

    # ------------------------------------------------------------ Lesen (alle Quellen)
    def termine(self, von, bis, suche=""):
        alle, fehler = [], []
        quellen = []
        if self.google_verbunden:
            quellen.append(("Google", self._google_termine))
        if self.apple_eingerichtet:
            quellen.append(("Apple", self._apple_termine))
        if self._zugang()["ha"]:
            quellen.append(("Home Assistant", self._ha_termine))
        if self._zugang()["ical"]:
            quellen.append(("iCal", self._ical_termine))
        for name, funktion in quellen:
            try:
                alle += funktion(von, bis)
            except KalenderFehler as e:
                fehler.append(f"{name}: {e}")
        gesehen, ergebnis = set(), []
        for t in alle:          # gleicher Termin ueber Anmeldung und iCal-Adresse nur einmal
            schluessel = (t["uid"], str(t["start"])) if t["uid"] else (t["titel"], str(t["start"]), t["kalender"])
            if schluessel in gesehen:
                continue
            gesehen.add(schluessel)
            ergebnis.append(t)
        if suche:
            s = _norm(suche)
            ergebnis = [t for t in ergebnis if s in _norm(t["titel"] + " " + t["ort"])]
        ergebnis.sort(key=lambda t: (_sortier(t["start"]), t["titel"]))
        return ergebnis, fehler

    def termine_text(self, von_tag=None, tage=1, suche=""):
        if not self.eingerichtet:
            return "Es ist noch kein Kalender eingerichtet. Das geht in den Einstellungen unter Dienste > Kalender."
        heute = dt.date.today()
        von_tag = von_tag or heute
        tage = max(1, min(int(tage or 1), 366))
        von = dt.datetime(von_tag.year, von_tag.month, von_tag.day).astimezone()
        bis = (dt.datetime.combine(von_tag + dt.timedelta(days=tage), dt.time())).astimezone()
        termine, fehler = self.termine(von, bis, suche)
        self._letzte = {str(i): t for i, t in enumerate(termine[:40], 1)}
        zeitraum = (f"{_tag(von_tag)}" if tage == 1 else f"{_tag(von_tag)} bis {_tag(von_tag + dt.timedelta(days=tage - 1))}")
        if termine:
            zeilen = [f"Termine {zeitraum}" + (f" mit '{suche}'" if suche else "") + ":"]
            zeilen += [f"{n}) {termin_text(t)}" for n, t in self._letzte.items()]
            if len(termine) > 40:
                zeilen.append(f"... und {len(termine) - 40} weitere.")
        else:
            zeilen = [f"Keine Termine {zeitraum}" + (f" mit '{suche}'" if suche else "") + "."]
        if fehler:
            zeilen.append("Nicht erreichbar: " + "; ".join(fehler))
        return "\n".join(zeilen)

    def termin_finden(self, nummer=None, suche=""):
        if nummer is not None and str(nummer).strip() in self._letzte:
            return self._letzte[str(nummer).strip()]
        if not suche:
            raise KalenderFehler("Welcher Termin? Bitte zuerst die Termine abfragen oder den Titel nennen.")
        von = dt.datetime.combine(dt.date.today(), dt.time()).astimezone()
        treffer, _ = self.termine(von, von + dt.timedelta(days=60), suche)
        treffer = [t for t in treffer if t["quelle"] != "ical"] or treffer
        if not treffer:
            raise KalenderFehler(f"In den naechsten 60 Tagen gibt es keinen Termin mit '{suche}'.")
        if len(treffer) > 1:
            self._letzte = {str(i): t for i, t in enumerate(treffer[:10], 1)}
            raise KalenderFehler("Es gibt mehrere passende Termine, bitte Nummer nennen:\n"
                                 + "\n".join(f"{n}) {termin_text(t)}" for n, t in self._letzte.items()))
        return treffer[0]

    # ------------------------------------------------------------ Schreiben
    def schreibbare(self):
        liste = []
        if self.google_verbunden:
            for k in self._google_kalender():
                if k["schreiben"]:
                    liste.append({"name": k["name"], "quelle": "google", "id": k["id"], "primaer": k["primaer"]})
        if self.apple_eingerichtet:
            for k in self._apple_kalender():
                liste.append({"name": k["name"], "quelle": "apple", "url": k["url"], "primaer": False})
        if self._zugang()["ha"]:
            for k in self._ha_kalender():
                if k["schreiben"]:
                    liste.append({"name": k["name"], "quelle": "ha", "id": k["id"], "primaer": False})
        return liste

    def _ziel(self, name=""):
        liste = self.schreibbare()
        if not liste:
            raise KalenderFehler("Es ist kein Kalender eingerichtet, in den ich eintragen darf. iCal-Adressen sind nur "
                                 "zum Lesen; zum Eintragen Google anmelden, Apple verbinden oder einen Home-Assistant-"
                                 "Kalender waehlen, der Eintraege erlaubt.")
        for wunsch in (name, self.standard_lesen()):
            if wunsch:
                w = _norm(wunsch)
                treffer = [k for k in liste if _norm(k["name"]) == w] or [k for k in liste if w in _norm(k["name"])]
                if treffer:
                    return treffer[0]
                if wunsch == name:
                    raise KalenderFehler(f"Einen Kalender '{name}' finde ich nicht. Moeglich: "
                                         + ", ".join(k["name"] for k in liste))
        return next((k for k in liste if k["primaer"]), liste[0])

    @staticmethod
    def _zeiten(start, ende=None, dauer_minuten=None, ganztags=False):
        s = zeit_lesen(start) if isinstance(start, str) else start
        if ganztags or not isinstance(s, dt.datetime):
            s = s.date() if isinstance(s, dt.datetime) else s
            e = zeit_lesen(ende) if isinstance(ende, str) and ende else ende
            e = (e.date() if isinstance(e, dt.datetime) else e) or s
            return s, max(e, s) + dt.timedelta(days=1), True      # Ende bei ganztags: Tag danach (iCalendar-Regel)
        if ende:
            e = zeit_lesen(ende) if isinstance(ende, str) else ende
            if not isinstance(e, dt.datetime):
                raise KalenderFehler("Das Ende braucht eine Uhrzeit, wenn der Beginn eine hat.")
        else:
            e = s + dt.timedelta(minutes=int(dauer_minuten or 60))
        if e <= s:
            raise KalenderFehler("Das Ende liegt vor dem Beginn.")
        return s, e, False

    @staticmethod
    def _ics(uid, titel, s, e, ganz, ort=""):
        import icalendar

        cal = icalendar.Calendar()
        cal.add("prodid", "-//TJ Manufaktur//Jarvis//DE")
        cal.add("version", "2.0")
        ev = icalendar.Event()
        ev.add("uid", uid)
        ev.add("dtstamp", dt.datetime.now(dt.timezone.utc))
        ev.add("summary", titel)
        ev.add("dtstart", s if ganz else s.astimezone(dt.timezone.utc))
        ev.add("dtend", e if ganz else e.astimezone(dt.timezone.utc))
        if ort:
            ev.add("location", ort)
        cal.add_component(ev)
        return cal.to_ical()

    @staticmethod
    def _google_zeit(wert, ganz):
        return {"date": wert.isoformat()} if ganz else {"dateTime": wert.isoformat()}

    def eintragen(self, titel, start, ende=None, dauer_minuten=None, ganztags=False, ort="", kalender=""):
        titel = (titel or "").strip()
        if not titel:
            raise KalenderFehler("Wie soll der Termin heissen?")
        s, e, ganz = self._zeiten(start, ende, dauer_minuten, ganztags)
        ziel = self._ziel(kalender)
        if ziel["quelle"] == "google":
            body = {"summary": titel, "start": self._google_zeit(s, ganz), "end": self._google_zeit(e, ganz)}
            if ort:
                body["location"] = ort
            self._g("POST", f"/calendars/{urllib.parse.quote(ziel['id'], safe='')}/events", json_daten=body)
        elif ziel["quelle"] == "ha":
            body = {"entity_id": ziel["id"], "summary": titel}
            if ganz:
                body.update(start_date=s.isoformat(), end_date=e.isoformat())
            else:
                body.update(start_date_time=s.isoformat(timespec="seconds"), end_date_time=e.isoformat(timespec="seconds"))
            if ort:
                body["location"] = ort
            self._ha_anfrage("POST", "/api/services/calendar/create_event", json_daten=body)
        else:
            benutzer, passwort, _ = self._apple_auth()
            uid = f"{uuid.uuid4()}@jarvis"
            r = self._dav("PUT", ziel["url"] + uid.split("@")[0] + ".ics", (benutzer, passwort),
                          body=self._ics(uid, titel, s, e, ganz, ort),
                          kopf={"Content-Type": "text/calendar; charset=utf-8", "If-None-Match": "*"})
            if r.status_code not in (200, 201, 204):
                raise KalenderFehler(f"Apple hat den Termin nicht angenommen ({r.status_code}).")
        neu = {"titel": titel, "start": s, "ende": e, "ganztags": ganz, "ort": ort or "", "kalender": ziel["name"]}
        return "Eingetragen: " + termin_text(neu)

    def _pruefen_schreibbar(self, t, was):
        if t["quelle"] == "ical":
            raise KalenderFehler(f"'{t['titel']}' kommt aus einer iCal-Adresse, die ist nur zum Lesen. Zum {was} bitte "
                                 "Google anmelden oder Apple verbinden.")
        if t["quelle"] == "ha":
            raise KalenderFehler(f"'{t['titel']}' liegt im Home-Assistant-Kalender. Dort kann ich nur neue Termine "
                                 f"eintragen; zum {was} bitte Home Assistant oder die Kalender-App nutzen.")
        if t["quelle"] == "google" and not t["ref"].get("schreiben"):
            raise KalenderFehler(f"Im Kalender '{t['kalender']}' darf ich nichts aendern.")
        if t["quelle"] == "apple" and t["serie"]:
            raise KalenderFehler(f"'{t['titel']}' ist ein Serientermin. Den bitte direkt in der Kalender-App {was.lower()}.")

    def loeschen(self, t):
        self._pruefen_schreibbar(t, "Loeschen")
        if t["quelle"] == "google":
            self._g("DELETE", f"/calendars/{urllib.parse.quote(t['ref']['kal'], safe='')}/events/"
                              f"{urllib.parse.quote(t['ref']['id'], safe='')}")
        else:
            benutzer, passwort, _ = self._apple_auth()
            kopf = {"If-Match": t["ref"]["etag"]} if t["ref"].get("etag") else {}
            r = self._dav("DELETE", t["ref"]["href"], (benutzer, passwort), kopf=kopf)
            if r.status_code == 412:
                raise KalenderFehler("Der Termin wurde inzwischen geaendert. Bitte die Termine neu abfragen.")
            if r.status_code not in (200, 204, 404):
                raise KalenderFehler(f"Apple hat das Loeschen abgelehnt ({r.status_code}).")
        self._letzte = {k: v for k, v in self._letzte.items() if v is not t}
        return "Geloescht: " + termin_text(t) + (" (nur dieser eine Termin der Serie)" if t["serie"] else "")

    def aendern(self, t, titel=None, start=None, ende=None, ort=None):
        self._pruefen_schreibbar(t, "Aendern")
        neu_titel = (titel or "").strip() or t["titel"]
        neu_ort = t["ort"] if ort is None else ort
        if start:
            s0 = zeit_lesen(start) if isinstance(start, str) else start
            ganz = not isinstance(s0, dt.datetime)
            if ende:
                s, e, ganz = self._zeiten(s0, ende, ganztags=ganz)
            else:
                dauer = (t["ende"] - t["start"]) if not t["ganztags"] and not ganz else None
                s, e, ganz = self._zeiten(s0, None, dauer.total_seconds() / 60 if dauer else 60, ganz)
        elif ende:
            s, e, ganz = self._zeiten(t["start"], ende, ganztags=t["ganztags"])
        else:
            s, e, ganz = t["start"], t["ende"], t["ganztags"]
        if t["quelle"] == "google":
            body = {"summary": neu_titel, "location": neu_ort, "start": self._google_zeit(s, ganz),
                    "end": self._google_zeit(e, ganz)}
            self._g("PATCH", f"/calendars/{urllib.parse.quote(t['ref']['kal'], safe='')}/events/"
                             f"{urllib.parse.quote(t['ref']['id'], safe='')}", json_daten=body)
        else:
            import icalendar

            benutzer, passwort, _ = self._apple_auth()
            cal = icalendar.Calendar.from_ical(t["ref"]["ics"])
            ev = next(iter(cal.walk("VEVENT")))
            for feld in ("SUMMARY", "LOCATION", "DTSTART", "DTEND", "DURATION", "DTSTAMP"):
                if feld in ev:
                    del ev[feld]
            ev.add("summary", neu_titel)
            if neu_ort:
                ev.add("location", neu_ort)
            ev.add("dtstart", s if ganz else s.astimezone(dt.timezone.utc))
            ev.add("dtend", e if ganz else e.astimezone(dt.timezone.utc))
            ev.add("dtstamp", dt.datetime.now(dt.timezone.utc))
            kopf = {"Content-Type": "text/calendar; charset=utf-8"}
            if t["ref"].get("etag"):
                kopf["If-Match"] = t["ref"]["etag"]
            r = self._dav("PUT", t["ref"]["href"], (benutzer, passwort), body=cal.to_ical(), kopf=kopf)
            if r.status_code == 412:
                raise KalenderFehler("Der Termin wurde inzwischen geaendert. Bitte die Termine neu abfragen.")
            if r.status_code not in (200, 201, 204):
                raise KalenderFehler(f"Apple hat die Aenderung abgelehnt ({r.status_code}).")
        neu = {"titel": neu_titel, "start": s, "ende": e, "ganztags": ganz, "ort": neu_ort, "kalender": t["kalender"]}
        return "Geaendert: " + termin_text(neu)
