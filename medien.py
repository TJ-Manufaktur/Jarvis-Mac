"""Radio, Podcasts, Einschlafgeraeusche und Sleep-Timer - ohne Konto und ohne Zusatzpakete.

- Sender: radio-browser.info (freie Senderdatenbank) plus eigene Favoriten aus den Einstellungen.
- Podcasts: Apple-Podcast-Verzeichnis (nur Suche) und der RSS-Feed des Podcasts; gespielt wird die neueste Folge.
- Einschlafgeraeusche (Regen, Meer, Rauschen) werden einmal lokal erzeugt (numpy) und in Schleife gespielt.
- Abgespielt wird in einem eigenen, unsichtbaren PowerShell-Prozess mit dem Windows-MediaPlayer.
  Adressen gehen nur als Umgebungsvariable hinein, nie in den Befehl (sie kommen aus dem Internet).
"""

import os
import re
import subprocess
import sys
import threading
import time
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

KEIN_FENSTER = 0x08000000 if sys.platform == "win32" else 0
KOPF = {"User-Agent": "Jarvis-Assistent/1.14 (privat)"}
RADIO_SERVER = ("https://de1.api.radio-browser.info", "https://at1.api.radio-browser.info",
                "https://nl1.api.radio-browser.info")

KLAENGE = {
    "regen": "Regen", "meer": "Meeresrauschen", "rauschen": "Rauschen", "braun": "braunes Rauschen",
    "weiss": "weisses Rauschen",
}
_KLANG_WORTE = [
    (r"regen\w*|regengeraeusch\w*|gewitter\w*", "regen"),
    (r"meer\w*|meeresrauschen|wellen\w*|brandung|strand", "meer"),
    (r"braunes rauschen", "braun"), (r"weisses rauschen", "weiss"),
    (r"rosa rauschen|rauschen|einschlafgeraeusch\w*|schlafgeraeusch\w*|einschlafklang\w*|white noise", "rauschen"),
]

# PowerShell-Spieler: meldet LAEUFT sobald Ton kommt, sonst FEHLER. Schleife fuer Klaenge.
_SPIELER = r"""
$ErrorActionPreference = 'Stop'
try {
  $w = New-Object -ComObject WMPlayer.OCX
  $w.settings.autoStart = $true
  $w.settings.volume = [int](100 * [double]$env:JARVIS_LAUT)
  $w.URL = $env:JARVIS_URL
  $w.controls.play()
  $eltern = [int]$env:JARVIS_ELTERN
  $gemeldet = $false
  $start = Get-Date
  $runde = 0
  while ($true) {
    Start-Sleep -Milliseconds 300
    $runde++
    if ($runde % 10 -eq 0 -and -not (Get-Process -Id $eltern -ErrorAction SilentlyContinue)) { exit 0 }
    $zustand = $w.playState      # 3 = spielt, 1 = gestoppt, 8 = Ende, 10 = bereit
    if (-not $gemeldet) {
      if ($zustand -eq 3) { [Console]::Out.WriteLine('LAEUFT'); [Console]::Out.Flush(); $gemeldet = $true }
      elseif (((Get-Date) - $start).TotalSeconds -gt 15) { [Console]::Out.WriteLine('FEHLER'); exit 2 }
    } elseif ($zustand -eq 1 -or $zustand -eq 8 -or $zustand -eq 10) {
      if ($env:JARVIS_SCHLEIFE -eq '1') { $w.controls.play() } else { exit 0 }
    }
  }
} catch { [Console]::Out.WriteLine('FEHLER ' + $_.Exception.Message); exit 1 }
"""


class MedienFehler(Exception):
    pass


def _norm(text):
    t = (text or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    t = re.sub(r"\b(hey|jarvis|bitte|mal|sir|doch|kannst du|koenntest du|uns|mir)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ================================================================ Sender und Podcasts finden

def favoriten_lesen(text):
    """Einstellungsfeld 'Name = Adresse' (eine Zeile pro Sender) -> {name: url}."""
    fav = {}
    for zeile in (text or "").splitlines():
        if "=" in zeile:
            name, url = zeile.split("=", 1)
            name, url = name.strip(), url.strip()
            if name and re.match(r"https?://", url):
                fav[name] = url
    return fav


def _sendername_passt(gesucht, name):
    g, n = _norm(gesucht).replace(" ", ""), _norm(name).replace(" ", "")
    return bool(g) and (g == n or n.startswith(g) or g in n)


def sender_suchen(name, favoriten=None, http=requests):
    """Gibt {'name', 'url', 'land'} zurueck. Favoriten zuerst, sonst radio-browser.info (deutsche Sender bevorzugt)."""
    for fav_name, url in (favoriten or {}).items():
        if _sendername_passt(name, fav_name):
            return {"name": fav_name, "url": url, "land": ""}
    letzter = None
    for server in RADIO_SERVER:
        try:
            r = http.get(f"{server}/json/stations/search", headers=KOPF, timeout=10,
                         params={"name": name, "limit": 30, "order": "clickcount", "reverse": "true", "hidebroken": "true"})
            r.raise_for_status()
            liste = r.json()
            break
        except Exception as e:
            letzter = e
    else:
        raise MedienFehler("Das Radioverzeichnis ist gerade nicht erreichbar.") from letzter
    kandidaten = [s for s in liste if s.get("url_resolved") or s.get("url")]
    if not kandidaten:
        raise MedienFehler(f"Einen Sender namens {name} finde ich nicht.")

    def wertung(s):
        n = _norm(s.get("name", "")).replace(" ", "")
        g = _norm(name).replace(" ", "")
        return (n == g, n.startswith(g), s.get("countrycode") in ("DE", "AT", "CH"),
                (s.get("codec") or "").upper() in ("MP3", "OGG", "FLAC"), int(s.get("clickcount") or 0),
                int(s.get("bitrate") or 0))

    s = max(kandidaten, key=wertung)
    return {"name": re.sub(r"\s+", " ", s.get("name", name)).strip()[:60], "url": s.get("url_resolved") or s["url"],
            "land": s.get("countrycode", "")}


def podcast_suchen(name, http=requests):
    """Neueste Folge eines Podcasts: {'podcast', 'titel', 'url'}."""
    try:
        r = http.get("https://itunes.apple.com/search", headers=KOPF, timeout=10,
                     params={"media": "podcast", "term": name, "country": "DE", "limit": 3})
        r.raise_for_status()
        treffer = [t for t in r.json().get("results", []) if t.get("feedUrl")]
    except Exception as e:
        raise MedienFehler("Das Podcast-Verzeichnis ist gerade nicht erreichbar.") from e
    if not treffer:
        raise MedienFehler(f"Einen Podcast namens {name} finde ich nicht.")
    pod = treffer[0]
    try:
        r = http.get(pod["feedUrl"], headers=KOPF, timeout=15)
        r.raise_for_status()
        wurzel = ET.fromstring(r.content)
    except Exception as e:
        raise MedienFehler("Den Podcast-Feed kann ich gerade nicht laden.") from e
    for item in wurzel.iter("item"):
        anhang = item.find("enclosure")
        if anhang is not None and re.match(r"https?://", anhang.get("url", "")):
            titel = (item.findtext("title") or "").strip()
            return {"podcast": pod.get("collectionName", name), "titel": titel[:120], "url": anhang.get("url")}
    raise MedienFehler("In diesem Podcast finde ich keine Folge zum Abspielen.")


# ================================================================ Einschlafgeraeusche erzeugen

def klang_datei(art, ordner, sekunden=60, rate=22050):
    """Erzeugt (einmalig) eine nahtlos wiederholbare WAV-Datei. Rauschen per FFT ist von Natur aus periodisch."""
    import numpy as np

    ordner = Path(ordner)
    pfad = ordner / f"{art}.wav"
    if pfad.exists() and pfad.stat().st_size > 1000:
        return pfad
    ordner.mkdir(parents=True, exist_ok=True)
    n = sekunden * rate
    zufall = np.random.default_rng({"regen": 1, "meer": 2, "rauschen": 3, "braun": 4, "weiss": 5}.get(art, 9))
    frequenzen = np.fft.rfftfreq(n, 1 / rate)
    f = np.maximum(frequenzen, 20.0)

    def rauschen(exponent, tief=20.0, hoch=None):
        spektrum = (zufall.normal(size=len(f)) + 1j * zufall.normal(size=len(f))) / f ** exponent
        spektrum[frequenzen < tief] = 0
        if hoch:
            spektrum[frequenzen > hoch] *= np.exp(-(frequenzen[frequenzen > hoch] - hoch) / hoch)
        x = np.fft.irfft(spektrum, n)
        return x / (np.abs(x).max() + 1e-9)

    t = np.arange(n) / rate
    if art == "weiss":
        x = rauschen(0.0, hoch=8000)
    elif art == "braun":
        x = rauschen(1.0, tief=30)
    elif art == "meer":
        x = rauschen(0.8, tief=40, hoch=2500)
        # Wellen: periodische Huellkurve (Perioden teilen 60 s), daher bleibt die Schleife nahtlos
        welle = 0.55 + 0.30 * np.sin(2 * np.pi * t / 10 - 1.2) + 0.12 * np.sin(2 * np.pi * t / 6 + 0.5) \
            + 0.06 * np.sin(2 * np.pi * t / 15)
        x = x * np.clip(welle, 0.12, 1.0) ** 1.6
    elif art == "regen":
        x = rauschen(0.5, tief=200, hoch=6000) * 0.55
        # Tropfen: kurze, gedaempfte Klicks an zufaelligen Stellen (zyklisch, also nahtlos)
        tropfen = np.zeros(n)
        stellen = zufall.integers(0, n, size=sekunden * 60)
        tropfen[stellen] = zufall.uniform(0.2, 1.0, size=len(stellen))
        kern = np.exp(-np.arange(int(rate * 0.012)) / (rate * 0.0025)) * np.sin(
            2 * np.pi * 3200 * np.arange(int(rate * 0.012)) / rate)
        tropfen = np.real(np.fft.ifft(np.fft.fft(tropfen) * np.fft.fft(kern, n)))
        x = x + 0.35 * tropfen / (np.abs(tropfen).max() + 1e-9)
    else:
        x = rauschen(0.5, tief=30, hoch=7000)
    x = x / (np.abs(x).max() + 1e-9) * 0.45          # eher leise: zum Einschlafen
    daten = (x * 32767).astype("<i2").tobytes()
    tmp = pfad.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(daten)
    tmp.replace(pfad)
    return pfad


# ================================================================ Abspielen

class _HttpQuelle:
    """Liest einen Internet-Audiostrom (Radio oder Podcast-MP3) fuer miniaudio. Erst beim Abspielen erzeugt."""

    FORMATE = {"mpeg": "MP3", "mp3": "MP3", "x-mpeg": "MP3", "mpeg3": "MP3", "ogg": "VORBIS", "vorbis": "VORBIS",
               "flac": "FLAC", "x-flac": "FLAC", "wav": "WAV", "x-wav": "WAV"}

    def __init__(self, url, zeitlimit=10):
        import urllib.request

        anfrage = urllib.request.Request(url, headers={"User-Agent": KOPF["User-Agent"], "Icy-MetaData": "0"})
        self.antwort = urllib.request.urlopen(anfrage, timeout=zeitlimit)
        typ = (self.antwort.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        self.format = self.FORMATE.get(typ.split("/")[-1])
        if not self.format and re.search(r"\.mp3(\?|$)", self.antwort.geturl() or url, flags=re.I):
            self.format = "MP3"
        self.zu = False

    def read(self, anzahl):
        if self.zu:
            return b""
        try:
            return self.antwort.read(anzahl) or b""
        except Exception:
            return b""

    def seek(self, offset, origin):
        return False

    def close(self):
        self.zu = True
        try:
            self.antwort.close()
        except Exception:
            pass


class StromSpieler:
    """Radio/Podcast direkt in Jarvis abspielen (miniaudio entpackt MP3/OGG/FLAC, PyAudio gibt aus).
    Vorteile: auf dem gewaehlten Ausgabegeraet, kein Windows Media Player noetig, Leiserdrehen ohne pycaw."""

    def __init__(self, url, geraet=None, lautstaerke=0.6, senken=None, lokal=True):
        """senken: weitere Ausgaben (z. B. Jarvis-Boxen) mit schreiben(pcm, rate, kanaele)/schliessen().
        lokal=False: nicht am PC abspielen, nur an die Senken."""
        self.url, self.geraet, self.lautstaerke = url, geraet, lautstaerke
        self.senken, self.lokal = list(senken or []), lokal
        self.geduckt = 1.0
        self.stopp = threading.Event()
        self.bereit = threading.Event()
        self.fehler = None
        self.quelle = None
        self.faden = threading.Thread(target=self._laufen, daemon=True)

    def starten(self, warten=15.0):
        self.faden.start()
        self.bereit.wait(warten)
        if not self.bereit.is_set() or self.fehler:
            self.anhalten()
            return False
        return True

    def laeuft(self):
        return self.faden.is_alive() and not self.stopp.is_set()

    def anhalten(self):
        self.stopp.set()
        if self.quelle:
            self.quelle.close()

    def _laufen(self):
        import miniaudio
        import pyaudio

        import audiogeraete

        pa = strom = None
        try:
            klasse = type("Quelle", (_HttpQuelle, miniaudio.StreamableSource), {})
            self.quelle = klasse(self.url)
            if self.stopp.is_set():
                return
            if not self.quelle.format:
                raise MedienFehler("Format wird nicht unterstuetzt (z. B. AAC).")
            stuecke = miniaudio.stream_any(self.quelle, getattr(miniaudio.FileFormat, self.quelle.format),
                                           output_format=miniaudio.SampleFormat.SIGNED16, nchannels=2,
                                           sample_rate=44100, frames_to_read=2048)
            erstes = next(stuecke)
            if self.lokal:
                pa = pyaudio.PyAudio()
                strom = audiogeraete.ausgabe_oeffnen(pa, self.geraet, 44100, 2)
            self.bereit.set()
            stueck = erstes
            while not self.stopp.is_set():
                daten = audiogeraete.leiser(stueck.tobytes(), self.lautstaerke * self.geduckt)
                for senke in self.senken:
                    senke.schreiben(daten, 44100, 2)
                if strom:
                    strom.write(daten)
                stueck = next(stuecke)
        except StopIteration:
            pass
        except Exception as e:
            self.fehler = e
            print(f"Stream: {e}")
        finally:
            self.bereit.set()
            self.stopp.set()
            for senke in self.senken:
                try:
                    senke.schliessen()
                except Exception:
                    pass
            if strom:
                try:
                    strom.stop_stream()
                    strom.close()
                except Exception:
                    pass
            if pa:
                pa.terminate()
            if self.quelle:
                self.quelle.close()


def intern_moeglich():
    try:
        import miniaudio  # noqa: F401
        import pyaudio  # noqa: F401
    except ImportError:
        return False
    return True


class Spieler:
    """Ein Medium zur Zeit. Laeuft als eigener Prozess, damit Jarvis nie haengt."""

    def __init__(self):
        import atexit

        self._lock = threading.RLock()
        self.prozess = None
        self.schleife = None     # KlangSchleife, wenn ein eigenes Ausgabegeraet gewaehlt ist
        self.was = None          # {"art": "radio|podcast|klang", "name": ..., "titel": ...}
        atexit.register(self.stoppen)       # beim Beenden von Jarvis nichts weiterspielen lassen

    def spielt(self):
        with self._lock:
            return bool(self.prozess and self.prozess.poll() is None) or bool(self.schleife and self.schleife.laeuft())

    def ducken(self, faktor):
        """Nur fuer die eigene Klangschleife; der PowerShell-Spieler wird ueber pycaw leiser gedreht."""
        if self.schleife:
            self.schleife.geduckt = faktor

    def pids(self):
        with self._lock:
            return {self.prozess.pid} if self.prozess and self.prozess.poll() is None else set()

    def stoppen(self):
        with self._lock:
            p, self.prozess, war = self.prozess, None, self.was
            schleife, self.schleife = self.schleife, None
            self.was = None
        if schleife:
            schleife.anhalten()
        if p and p.poll() is None:
            try:
                p.terminate()
                p.wait(3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        return war

    def abspielen(self, url, info, lautstaerke=0.6, schleife=False, warten=17.0, geraet=None, datei=None,
                  senken=None, lokal=True):
        """Startet die Wiedergabe und wartet, bis Ton kommt. Wirft MedienFehler, wenn nicht.
        geraet + datei: Klang direkt auf dem gewaehlten Ausgabegeraet (Radio-Streams immer ueber den Windows-Standard)."""
        self.stoppen()
        if datei and (intern_moeglich() or (senken and not lokal)):
            import audiogeraete

            s = audiogeraete.KlangSchleife(datei, geraet, lautstaerke, senken=senken, lokal=lokal)
            if not s.starten():
                raise MedienFehler("Das Ausgabegeraet laesst sich gerade nicht oeffnen.")
            with self._lock:
                self.schleife, self.was = s, dict(info)
            return True
        if re.match(r"https?://", str(url)) and intern_moeglich():
            s = StromSpieler(url, geraet, lautstaerke, senken=senken, lokal=lokal)
            if s.starten(warten):
                with self._lock:
                    self.schleife, self.was = s, dict(info)
                return True
            print(f"Interner Spieler ging nicht ({s.fehler}), versuche den Windows Media Player.")
        if senken and not lokal:
            raise MedienFehler("Dieser Sender laesst sich auf den Boxen nicht abspielen (Format). Versuch einen anderen.")
        if sys.platform == "darwin":
            raise MedienFehler("Dieser Sender sendet in einem Format (AAC), das Jarvis auf dem Mac noch nicht abspielen kann. "
                               "Versuch einen anderen Sender oder sag den Namen etwas genauer.")
        if sys.platform != "win32":
            raise MedienFehler("Abspielen geht nur unter Windows.")
        umgebung = dict(os.environ, JARVIS_URL=str(url), JARVIS_LAUT=f"{max(0.05, min(1.0, lautstaerke)):.2f}",
                        JARVIS_SCHLEIFE="1" if schleife else "0", JARVIS_ELTERN=str(os.getpid()))
        p = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass",
                              "-Command", _SPIELER], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, env=umgebung, creationflags=KEIN_FENSTER, text=True)
        zeile = []
        leser = threading.Thread(target=lambda: zeile.append(p.stdout.readline().strip()), daemon=True)
        leser.start()
        leser.join(warten)
        if not zeile or not zeile[0].startswith("LAEUFT"):
            try:
                p.kill()
            except Exception:
                pass
            grund = (zeile[0] if zeile else "keine Antwort").replace("FEHLER", "").strip()
            print(f"Windows Media Player: {grund or 'kein Ton'}")
            raise MedienFehler("Das laesst sich gerade nicht abspielen. Vielleicht ist der Sender offline, versuch einen "
                               "anderen oder sag den Namen etwas genauer.")
        with self._lock:
            self.prozess, self.was = p, dict(info)
        return True


# ================================================================ Sprachbefehle ohne KI

def _dauer(text):
    import alltag

    return alltag._dauer_aus_text(text)


_DAUER = r"((?:\d+|[a-z]+)(?: (?:und )?(?:\d+|[a-z]+))? (?:stunden?|minuten?|std|min)|(?:eine )?halbe stunde|(?:eine )?viertelstunde)"


def lokaler_befehl(text):
    """(aktion, daten) oder None. aktionen: radio, podcast, klang, stopp, status, schlaf, schlaf_aus.
    'stopp' mit {'allgemein': True} nur ausfuehren, wenn gerade etwas laeuft."""
    t = _norm(text)
    if not t or len(t.split()) > 14:
        return None
    # Sleep-Timer
    if re.fullmatch(r"(?:den |die )?(?:sleep ?timer|schlaf ?timer|einschlaf ?timer|ausschalt ?timer) (?:aus|loeschen|stopp|abbrechen)"
                    r"|(?:loesch|stopp|beend)e? (?:den )?(?:sleep ?timer|schlaf ?timer|einschlaf ?timer)", t):
        return "schlaf_aus", {}
    m = (re.fullmatch(rf"(?:stell |starte? |mach )?(?:einen |den )?(?:sleep ?timer|schlaf ?timer|einschlaf ?timer)(?: auf| fuer| von| in)? {_DAUER}", t)
         or re.fullmatch(rf"(?:mach|schalte?|stell|stopp|stoppe)(?: dich| die musik| das radio| alles| es| musik| den ton)? in {_DAUER} (?:aus|ab)", t)
         or re.fullmatch(rf"(?:hoer|hoere) in {_DAUER} (?:auf|auf zu spielen)", t)
         or re.fullmatch(rf"(?:mach|schalte?) (?:die musik|das radio|alles|den ton) in {_DAUER} (?:aus|ab)", t))
    if m and _dauer(m.group(1)):
        return "schlaf", {"sekunden": _dauer(m.group(1))}
    # Einschlafgeraeusche
    m = re.fullmatch(rf"(?:spiel|spiele|mach|starte?|lass|ich (?:will|moechte)|ich brauche)(?: ein| eine| einen| das| etwas| ein bisschen| bitte)?"
                     rf"(?: zum einschlafen)? (.+?)(?: an| ab| laufen| hoeren)?(?: zum einschlafen)?(?: (?:fuer|die naechsten) {_DAUER})?", t)
    if m:
        for muster, art in _KLANG_WORTE:
            if re.fullmatch(rf"(?:das |die |den )?(?:{muster})(?: geraeusche?| klang| klaenge| sound)?", m.group(1)):
                return "klang", {"art": art, "sekunden": _dauer(m.group(2)) if m.group(2) else None}
    # Radio stoppen / Status
    if re.fullmatch(r"(?:das |den )?(?:radio|podcast|sender|regen|rauschen|meeresrauschen|einschlafgeraeusche?) (?:aus|stopp|stop|beenden|ausschalten|abschalten)"
                    r"|(?:mach|schalte?|stell) (?:das |den )?(?:radio|podcast|regen|rauschen|meeresrauschen|geraeusch|geraeusche) (?:aus|ab)"
                    r"|(?:stopp|stoppe|beende) (?:das |den )?(?:radio|podcast|regen|rauschen|meeresrauschen)", t):
        return "stopp", {"allgemein": False}
    if re.fullmatch(r"stopp|stop|aus|ruhe|pause|musik (?:aus|stopp|stop|pause)|(?:halt|stopp)(?: die)? musik|sei (?:still|ruhig)|mach aus", t):
        return "stopp", {"allgemein": True}
    if re.fullmatch(r"(?:welcher sender|was) (?:laeuft|spielt|ist das)(?: gerade| da)?(?: im radio)?|welcher sender ist das", t):
        return "status", {"allgemein": True}
    # Podcast
    m = (re.fullmatch(r"(?:spiel|spiele|starte?|hoer|hoere)(?: die)? (?:neueste |letzte |aktuelle |neue )?(?:folge|episode) (?:von|vom|des|aus dem) (?:podcast )?(.+)", t)
         or re.fullmatch(r"(?:spiel|spiele|starte?)(?: den| die)? (?:podcast|neuesten podcast) (?:von |vom )?(.+)", t)
         or re.fullmatch(r"(?:spiel|spiele|starte?)(?: den| die)? (.+?) podcast", t))
    if m:
        return "podcast", {"name": m.group(1).strip()}
    # Radio
    if re.fullmatch(r"(?:spiel|spiele|starte?|mach|schalte?)(?: das| den)? radio(?: an| ein)?|radio (?:an|ein)", t):
        return "radio", {"sender": None}
    m = (re.fullmatch(r"(?:spiel|spiele|starte?|schalte? (?:auf|um auf)|hoer|hoere|mach)(?: das| den)? (?:radio ?sender|sender|radio) (.+?)(?: an| ein| ab)?", t)
         or re.fullmatch(r"(?:spiel|spiele|starte?|mach)(?: das| den)? (.+?) (?:im radio|als radio|radio|als sender)(?: an| ein)?", t)
         or re.fullmatch(r"radio (.+?)(?: an| ein| bitte)?", t))
    if m and m.group(1) not in ("aus", "stopp", "an", "ein"):
        name = m.group(1).strip()
        return "radio", {"sender": ("radio " + name) if m.re.pattern.startswith("radio ") else name}
    return None
