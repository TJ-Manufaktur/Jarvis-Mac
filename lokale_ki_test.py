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


class ChatOllama:
    """Nachgebautes /api/chat: merkt sich die Anfragen, antwortet erst mit Werkzeug-Aufruf, dann mit Text."""

    def __init__(self, kein_denken=False):
        self.anfragen, self.kein_denken = [], kein_denken

    def post(self, url, json=None, **k):
        self.anfragen.append(json)
        if self.kein_denken and "think" in json:
            r = _Antwort(400)
            r.text = '{"error":"model does not support thinking"}'
            return r
        if len(self.anfragen) == 1 or (self.kein_denken and len(self.anfragen) == 2):
            return _Antwort(daten={"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "wetter", "arguments": {"ort": "Berlin"}}}]}})
        return _Antwort(daten={"message": {"role": "assistant", "content": "Es sind 3 Grad."}})


def _j(d):
    return json.dumps(d).encode()


def pruefen():
    U = lokale_ki.U
    assert lokale_ki.vorschlag(8) == U + "qwen3.5-abliterated:4b" and lokale_ki.vorschlag(16) == U + "gemma-4-abliterated:e4b"
    assert lokale_ki.vorschlag(24) == U + "gemma-4-abliterated:12b"
    assert lokale_ki.vorschlag(64) == U + "Qwen4-abliterated:35b-a3b-UD-Q4_K_M"
    assert lokale_ki.vorschlag(48) == U + "qwen3.6-abliterated:35b" and lokale_ki.vorschlag(32) == U + "gemma-4-abliterated:26b"
    assert lokale_ki.vorschlag(4) == U + "qwen3.5-abliterated:2b"
    assert all(lokale_ki.ist_unzensiert(m) for m in lokale_ki.MODELLE) and len(lokale_ki.MODELLE) >= 12   # nur unzensiert
    assert "hf.co/AtomicChat/Qwen3.8-27B-Uncensored-GGUF:Q4_K_M" in lokale_ki.MODELLE
    assert not lokale_ki.ist_unzensiert("qwen3.5:9b") and lokale_ki.ist_unzensiert("x/gemma-4-31B-it-uncensored-heretic")
    assert all(lokale_ki.vorschlag(r) in lokale_ki.MODELLE for r in (0, 4, 8, 12, 16, 24, 32, 128))
    assert "ab 16 GB RAM" in lokale_ki.anzeige(U + "gemma-4-abliterated:e4b")
    ollama = FalschesOllama()
    assert lokale_ki.laeuft(ollama) == "0.40.12" and lokale_ki.laeuft(FalschesOllama(laeuft=False)) is None
    assert lokale_ki.ist_vorhanden("gemma4:e2b", lokale_ki.vorhandene(ollama))
    meldungen = []
    assert lokale_ki.laden(U + "qwen3.5-abliterated:9b", meldungen.append, http=ollama)
    assert "50 %" in " ".join(meldungen) and meldungen[-1].endswith("ist bereit.")
    assert lokale_ki.ist_vorhanden(U + "qwen3.5-abliterated:9b", lokale_ki.vorhandene(ollama))
    for http, modell in ((FalschesOllama(laeuft=False), U + "qwen3.5-abliterated:4b"),
                         (FalschesOllama(fehler="kein Platz"), U + "qwen3.5-abliterated:4b"), (ollama, "unbekannt:1b"),
                         (ollama, "qwen3.5:9b")):                       # zensierte bietet Jarvis nicht zum Laden an
        try:
            lokale_ki.laden(modell, http=http)
            raise AssertionError("Fehler nicht erkannt")
        except lokale_ki.LokalFehler:
            pass
    # Gespraech ueber /api/chat
    import json as js

    o = ChatOllama()
    werkzeug = [{"type": "function", "function": {"name": "wetter", "parameters": {"type": "object", "properties": {"ort": {}}}}}]
    nachrichten = [{"role": "system", "content": "Du bist Jarvis."},
                   {"role": "user", "content": [{"type": "text", "text": "Was siehst du?"},
                                                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}]}]
    a = lokale_ki.chat("qwen4:35b-a3b", nachrichten, werkzeug, http=o, ram_gb=64)
    erste = o.anfragen[0]
    assert erste["think"] is False and erste["keep_alive"] == "60m" and erste["options"]["num_ctx"] == 32768
    assert erste["messages"][1]["images"] == ["QUJD"] and erste["messages"][1]["content"] == "Was siehst du?"
    assert a["tool_calls"][0]["function"]["name"] == "wetter"
    assert js.loads(a["tool_calls"][0]["function"]["arguments"]) == {"ort": "Berlin"}
    weiter = nachrichten + [a, {"role": "tool", "tool_call_id": a["tool_calls"][0]["id"], "content": "3 Grad"}]
    b = lokale_ki.chat("qwen4:35b-a3b", weiter, werkzeug, http=o, ram_gb=64)
    zweite = o.anfragen[1]["messages"]
    assert zweite[2]["tool_calls"][0]["function"]["arguments"] == {"ort": "Berlin"}
    assert zweite[3] == {"role": "tool", "content": "3 Grad", "tool_name": "wetter"}
    assert b == {"role": "assistant", "content": "Es sind 3 Grad."}
    assert lokale_ki.chat("x", nachrichten, None, nachdenken=True, http=ChatOllama(), ram_gb=8) is not None
    o2 = ChatOllama(kein_denken=True)                       # Modell ohne Denk-Modus -> ohne "think" nochmal
    assert lokale_ki.chat("gemma4:e2b", nachrichten, werkzeug, http=o2, ram_gb=8)["tool_calls"]
    assert "think" not in o2.anfragen[1] and o2.anfragen[1]["options"]["num_ctx"] == 16384
    o3 = ChatOllama()
    lokale_ki.chat("x", nachrichten, None, http=o3, ram_gb=8, adresse="http://macbook.local:11434")
    assert o3.anfragen[0]["options"]["num_ctx"] == 32768
    assert lokale_ki.adresse_aus({}) == "http://localhost:11434"
    assert lokale_ki.adresse_aus({"ollama_adresse": "macbook.local"}) == "http://macbook.local:11434"
    assert lokale_ki.adresse_aus({"ollama_adresse": "http://192.168.1.20:11434/v1/chat/completions"}) == "http://192.168.1.20:11434"
    assert lokale_ki.adresse_aus({"ollama_adresse": "http://mac:9000/"}) == "http://mac:9000"
    return True


if __name__ == "__main__":
    print("Lokale-KI-Test BESTANDEN" if pruefen() else "FEHLER")
