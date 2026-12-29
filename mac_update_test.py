"""Tests fuer mac_update.py und mac_helfer.py ohne Internet (nachgebautes GitHub)."""

import hashlib
import io
import subprocess
import tempfile
from pathlib import Path

import mac_helfer
import mac_update


class _Antwort:
    def __init__(self, status=200, daten=None, inhalt=b""):
        self.status_code, self._daten, self.inhalt = status, daten, inhalt
        self.text = inhalt.decode(errors="ignore")
        self.headers = {"Content-Length": str(len(inhalt))}

    def json(self):
        return self._daten

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, n):
        f = io.BytesIO(self.inhalt)
        while True:
            b = f.read(n)
            if not b:
                return
            yield b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FalschesGitHub:
    def __init__(self, tag="mac-42", dmg=b"neue app", sha=None, status=200, dateien=True):
        self.tag, self.dmg, self.status, self.dateien = tag, dmg, status, dateien
        self.sha = sha if sha is not None else hashlib.sha256(dmg).hexdigest()

    def get(self, url, **k):
        if "/releases?" in url:
            if self.status != 200:
                return _Antwort(self.status)
            assets = [{"name": "Jarvis.dmg", "browser_download_url": "https://x/Jarvis.dmg"},
                      {"name": "Jarvis.dmg.sha256", "browser_download_url": "https://x/Jarvis.dmg.sha256"}]
            assets = assets if self.dateien else assets[:1]
            neu = {"tag_name": self.tag, "name": "Jarvis 1.17.0 fuer Mac (Bau 42)", "body": "Neu: X", "assets": assets}
            # GitHub liefert die Liste nicht unbedingt nach Baunummer sortiert (alle Baus am selben Commit)
            alt = {"tag_name": "mac-40", "name": "alt", "assets": assets}
            entwurf = {"tag_name": "mac-99", "name": "Entwurf", "draft": True, "assets": assets}
            return _Antwort(daten=[alt, neu, entwurf, {"tag_name": "v1.16.2-mac", "assets": assets}])
        if url.endswith(".sha256"):
            return _Antwort(inhalt=f"{self.sha}  Jarvis.dmg\n".encode())
        if url.endswith("Jarvis.dmg"):
            return _Antwort(inhalt=self.dmg)
        return _Antwort(404)


def pruefen():
    assert mac_update.bau_aus_tag("mac-42") == 42 and mac_update.bau_aus_tag("v1.16.2-mac") == 0
    q = mac_update.QUELLE_STANDARD
    info = mac_update.pruefen(q, 41, FalschesGitHub())
    assert info and info["bau"] == 42 and info["dmg"].endswith("Jarvis.dmg")
    assert mac_update.pruefen(q, 42, FalschesGitHub()) is None                 # schon aktuell
    assert mac_update.pruefen(q, 39, FalschesGitHub())["bau"] == 42             # hoechster Bau, nicht der erste
    assert mac_update.pruefen(q, 1, FalschesGitHub(dateien=False)) is None     # Pruefsumme fehlt -> nicht anbieten
    for http, quelle in ((FalschesGitHub(status=404), q), (FalschesGitHub(), "kaputt; rm -rf x")):
        try:
            mac_update.pruefen(quelle, 1, http)
            raise AssertionError("Fehler nicht erkannt")
        except mac_update.UpdateFehler:
            pass
    with tempfile.TemporaryDirectory() as ordner:
        pfad = mac_update.laden(info, http=FalschesGitHub(), ordner=ordner)
        assert Path(pfad).read_bytes() == b"neue app"
        try:
            mac_update.laden(info, http=FalschesGitHub(sha="0" * 64), ordner=ordner)
            raise AssertionError("falsche Pruefsumme angenommen")
        except mac_update.UpdateFehler:
            assert not (Path(ordner) / "Jarvis.dmg").exists()
    import sys

    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            assert str(mac_update.app_pfad()).endswith(".app"), mac_update.app_pfad()
    else:
        assert mac_update.app_pfad() is None                   # aus dem Quellcode: kein App-Pfad
    # Update-Skript ist gueltiges bash
    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as f:
        f.write(mac_update.SKRIPT)
    assert subprocess.run(["bash", "-n", f.name]).returncode == 0
    Path(f.name).unlink()
    # Menueleiste: Befehle tragen den Schluessel, nur bekannte Aktionen
    url = mac_helfer.aktion_url(8765, "zeigen", "abc")
    assert url.startswith("http://127.0.0.1:8765/aktion?") and "schluessel=abc" in url
    assert {was for _, was in mac_helfer.MENUE if was} <= {"zeigen", "stopp", "fehlerbericht", "einstellungen", "beenden"}
    return True


if __name__ == "__main__":
    print("Mac-Update-Test BESTANDEN" if pruefen() else "FEHLER")
