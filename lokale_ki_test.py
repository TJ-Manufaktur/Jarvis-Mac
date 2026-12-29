"""Test fuer lokale_ki.py mit einem nachgebauten Ollama (ohne Internet)."""

import json

import lokale_ki


class _Antwort:
    def __init__(self, status=200, daten=None, zeilen=None):
        self.status_code, self._daten, self._zeilen = status, daten or {}, zeilen or []

    def json(self):
        return self._daten

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_lines(self):
        return iter(self._zeilen)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FalschesOllama:
    def __init__(self, laeuft=True, fehler=None):
        self.laeuft, self.fehler, self.geladen = laeuft, fehler, ["gemma4:e2b"]

    def get(self, url, **k):
        if not self.laeuft:
            raise ConnectionError("aus")
        if url.endswith("/api/version"):
            return _Antwort(daten={"version": "0.40.12"})
        if url.endswith("/api/tags"):
            return _Antwort(daten={"models": [{"name": m} for m in self.geladen]})
        return _Antwort(404)

    def post(self, url, json=None, **k):
        if self.fehler:
            return _Antwort(zeilen=[_j({"error": self.fehler})])
        self.geladen.append(json["model"])
        return _Antwort(zeilen=[_j({"status": "pulling manifest"}), _j({"total": 100, "completed": 0}),
                                _j({"total": 100, "completed": 50}), b"", _j({"total": 100, "completed": 100}),
                                _j({"status": "success"})])


def _j(d):
    return json.dumps(d).encode()


def pruefen():
    assert lokale_ki.vorschlag(8) == "qwen3.5:4b" and lokale_ki.vorschlag(16) == "gemma4:e4b"
    assert lokale_ki.vorschlag(24) == "gemma4:12b" and lokale_ki.vorschlag(64) == "qwen4:35b-a3b"
    assert lokale_ki.vorschlag(48) == "qwen3.6:35b"
    assert lokale_ki.vorschlag(32) == "gemma4:26b"
    assert all(lokale_ki.vorschlag(r) in lokale_ki.MODELLE for r in (0, 4, 8, 12, 16, 24, 32, 128))
    assert "ab 16 GB RAM" in lokale_ki.anzeige("gemma4:e4b")
    ollama = FalschesOllama()
    assert lokale_ki.laeuft(ollama) == "0.40.12" and lokale_ki.laeuft(FalschesOllama(laeuft=False)) is None
    assert lokale_ki.ist_vorhanden("gemma4:e2b", lokale_ki.vorhandene(ollama))
    meldungen = []
    assert lokale_ki.laden("qwen3.5:9b", meldungen.append, http=ollama)
    assert "50 %" in " ".join(meldungen) and meldungen[-1].endswith("ist bereit.")
    assert lokale_ki.ist_vorhanden("qwen3.5:9b", lokale_ki.vorhandene(ollama))
    for http, modell in ((FalschesOllama(laeuft=False), "qwen3.5:4b"), (FalschesOllama(fehler="kein Platz"), "qwen3.5:4b"),
                         (ollama, "unbekannt:1b")):
        try:
            lokale_ki.laden(modell, http=http)
            raise AssertionError("Fehler nicht erkannt")
        except lokale_ki.LokalFehler:
            pass
    return True


if __name__ == "__main__":
    print("Lokale-KI-Test BESTANDEN" if pruefen() else "FEHLER")
