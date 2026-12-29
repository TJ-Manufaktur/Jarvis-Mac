"""Automatische Updates fuer Jarvis auf dem Mac - ohne GitHub-Token.

Quelle ist ein eigenes GitHub-Projekt, in dem nur die fertigen Mac-Releases liegen (Jarvis.dmg + Pruefsumme), Standard
`TJ-Manufaktur/Jarvis-Mac-Updates`. Der Mac-Bau legt dort bei jedem Bau ein Release `mac-<Baunummer>` ab, wenn das
Secret MAC_UPDATES_TOKEN gesetzt ist. Jarvis vergleicht die Baunummer mit der eigenen (Datei mac_build.txt in der App),
laedt die .dmg, prueft die SHA-256-Pruefsumme, ersetzt die App und startet sie neu.
"""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import requests

QUELLE_STANDARD = "TJ-Manufaktur/Jarvis-Mac-Updates"
DMG = "Jarvis.dmg"


class UpdateFehler(Exception):
    pass


def eigener_bau(ressource):
    """Baunummer dieser App (0 = Start aus dem Quellcode)."""
    try:
        return int(Path(ressource("mac_build.txt")).read_text().split()[0])
    except Exception:
        return 0


def bau_aus_tag(tag):
    m = re.fullmatch(r"mac-(\d+)", str(tag or "").strip())
    return int(m.group(1)) if m else 0


def pruefen(quelle, bau, http=requests):
    """None, wenn es nichts Neues gibt. Sonst {'bau', 'name', 'notes', 'dmg', 'sha'}.
    Nimmt den Bau mit der HOECHSTEN Nummer aus der Release-Liste - nicht 'releases/latest': GitHub sortiert 'latest'
    nach dem Datum des Commits, und alle Mac-Baus haengen am selben Commit (dann ist 'latest' zufaellig ein alter Bau)."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", quelle or ""):
        raise UpdateFehler("Keine gueltige Update-Quelle eingestellt.")
    r = http.get(f"https://api.github.com/repos/{quelle}/releases?per_page=30",
                 headers={"Accept": "application/vnd.github+json", "User-Agent": "Jarvis-Mac"}, timeout=15)
    if r.status_code == 404:
        raise UpdateFehler("Die Update-Quelle gibt es (noch) nicht oder sie ist nicht oeffentlich.")
    if r.status_code in (403, 429):
        raise UpdateFehler("GitHub hat gerade zu viele Anfragen - spaeter noch einmal versuchen.")
    r.raise_for_status()
    bester = None
    for daten in r.json() or []:
        if daten.get("draft") or daten.get("prerelease"):
            continue
        neu = bau_aus_tag(daten.get("tag_name"))
        dateien = {a.get("name"): a.get("browser_download_url") for a in daten.get("assets", [])}
        if neu <= bau or DMG not in dateien or DMG + ".sha256" not in dateien:
            continue
        if bester is None or neu > bester["bau"]:
            bester = {"bau": neu, "name": daten.get("name") or daten.get("tag_name"), "notes": daten.get("body") or "",
                      "dmg": dateien[DMG], "sha": dateien[DMG + ".sha256"]}
    return bester


def laden(info, fortschritt=lambda t: None, http=requests, ordner=None):
    """Laedt die .dmg und prueft die Pruefsumme. Gibt den Pfad zurueck."""
    ordner = Path(ordner or tempfile.mkdtemp(prefix="jarvis-update-"))
    soll = http.get(info["sha"], timeout=30, headers={"User-Agent": "Jarvis-Mac"})
    soll.raise_for_status()
    soll = soll.text.split()[0].strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", soll):
        raise UpdateFehler("Die Pruefsumme der neuen Version ist ungueltig.")
    ziel = ordner / DMG
    h = hashlib.sha256()
    with http.get(info["dmg"], stream=True, timeout=(15, 600), headers={"User-Agent": "Jarvis-Mac"}) as r:
        r.raise_for_status()
        gesamt = int(r.headers.get("Content-Length") or 0)
        fertig, letzte = 0, -1
        with open(ziel, "wb") as f:
            for stueck in r.iter_content(1 << 20):
                f.write(stueck)
                h.update(stueck)
                fertig += len(stueck)
                if gesamt:
                    p = fertig * 100 // gesamt
                    if p != letzte:
                        letzte = p
                        fortschritt(f"Neue Jarvis-Version wird geladen ... {p} %")
    if h.hexdigest() != soll:
        ziel.unlink(missing_ok=True)
        raise UpdateFehler("Pruefsumme stimmt nicht - Update verworfen.")
    return ziel


def app_pfad():
    """Pfad zu Jarvis.app (nur in der gebauten App), sonst None."""
    if not getattr(sys, "frozen", False):
        return None
    p = Path(sys.executable).resolve()
    for teil in [p] + list(p.parents):
        if teil.suffix == ".app":
            return teil
    return None


SKRIPT = r'''#!/bin/bash
# Jarvis-Update (Mac): wartet auf das Ende von Jarvis, ersetzt die App und startet sie neu.
PID="$1"; DMG="$2"; APP="$3"; LOG="$4"
exec >>"$LOG" 2>&1
echo "$(date) Update startet"
for i in $(seq 1 60); do kill -0 "$PID" 2>/dev/null || break; sleep 0.5; done
MNT=$(mktemp -d /tmp/jarvis-dmg.XXXXXX)
hdiutil attach -nobrowse -readonly -noautoopen -mountpoint "$MNT" "$DMG" || { echo "attach fehlgeschlagen"; open "$APP"; exit 1; }
if [ ! -d "$MNT/Jarvis.app" ]; then echo "Jarvis.app fehlt in der dmg"; hdiutil detach "$MNT" -quiet; open "$APP"; exit 1; fi
rm -rf "$APP.neu" "$APP.alt"
ditto "$MNT/Jarvis.app" "$APP.neu" || { echo "kopieren fehlgeschlagen"; hdiutil detach "$MNT" -quiet; open "$APP"; exit 1; }
hdiutil detach "$MNT" -quiet
mv "$APP" "$APP.alt" && mv "$APP.neu" "$APP" || { echo "ersetzen fehlgeschlagen"; [ -d "$APP" ] || mv "$APP.alt" "$APP"; open "$APP"; exit 1; }
rm -rf "$APP.alt"
xattr -dr com.apple.quarantine "$APP" 2>/dev/null
rm -f "$DMG"
echo "$(date) Update fertig"
open "$APP"
'''


def installieren(dmg, app, protokoll):
    """Startet das Update-Skript (laeuft weiter, wenn Jarvis sich beendet). Jarvis muss sich danach beenden."""
    app = Path(app)
    if not os.access(app.parent, os.W_OK):
        raise UpdateFehler(f"Keine Schreibrechte fuer {app.parent}. Bitte die neue Jarvis.dmg von Hand installieren.")
    skript = Path(tempfile.gettempdir()) / "jarvis_mac_update.sh"
    skript.write_text(SKRIPT)
    skript.chmod(0o700)
    subprocess.Popen(["/bin/bash", str(skript), str(os.getpid()), str(dmg), str(app), str(protokoll)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)
