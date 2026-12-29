"""Lokale KI ueber Ollama (Qwen, Gemma): Modellauswahl passend zum Arbeitsspeicher, Download, Pruefung.

Ollama ist ein eigenes, kostenloses Programm (ollama.com). Standard ist dieser Rechner (http://localhost:11434) - Fragen
verlassen ihn dann nicht. Mit der Einstellung "ollama_adresse" kann Ollama auch auf einem anderen Rechner im Heimnetz laufen
(z. B. einem Mac mit viel Speicher: http://macbook.local:11434). Auf Macs mit Apple-Chip laeuft das besonders gut,
weil Grafik und Arbeitsspeicher gemeinsam genutzt werden.
"""

import json

import requests

ADRESSE = "http://localhost:11434"
DOWNLOAD_SEITE = "https://ollama.com/download"

# Alle koennen Werkzeuge (Timer, Licht, Wetter ...) aufrufen. ram = empfohlener Arbeitsspeicher in GB.
MODELLE = {
    "qwen3.5:4b": {"name": "Qwen 3.5 klein (Alibaba)", "gb": 4, "ram": 8,
                   "info": "schnell, auch fuer Macs mit 8 GB"},
    "gemma4:e2b": {"name": "Gemma 4 klein (Google)", "gb": 7, "ram": 8,
                   "info": "fuer Laptops gebaut, gutes Deutsch"},
    "qwen3.5:9b": {"name": "Qwen 3.5 mittel (Alibaba)", "gb": 8, "ram": 16,
                   "info": "gute Mischung aus Tempo und Koennen"},
    "gemma4:e4b": {"name": "Gemma 4 mittel (Google)", "gb": 10, "ram": 16,
                   "info": "empfohlen ab 16 GB"},
    "gemma4:12b": {"name": "Gemma 4 gross (Google)", "gb": 8, "ram": 24,
                   "info": "klueger, braucht mehr Speicher"},
    "gemma4:26b": {"name": "Gemma 4 26B MoE (Google)", "gb": 19, "ram": 32,
                   "info": "gross, aber schnell (nur 4 Mrd. Parameter aktiv)"},
    "qwen3.6:27b": {"name": "Qwen 3.6 sehr gross (Alibaba)", "gb": 19, "ram": 32,
                    "info": "nur fuer Macs mit viel Speicher"},
    "qwen3.6:35b": {"name": "Qwen 3.6 35B MoE (Alibaba)", "gb": 23, "ram": 48,
                    "info": "stark beim Programmieren und trotzdem schnell (wenige Parameter aktiv)"},
    "qwen4:35b-a3b": {"name": "Qwen 4 35B MoE (Alibaba, neuestes)", "gb": 37, "ram": 64,
                      "info": "neuestes Qwen, braucht Ollama 0.40.21 oder neuer"},
    "qwen3-coder:30b": {"name": "Qwen3 Coder 30B MoE (Alibaba, Programmieren)", "gb": 19, "ram": 32,
                        "info": "stark beim Programmieren, schnell (nur 3 Mrd. Parameter aktiv) - gut als Coding-Modell"},
    "devstral:24b": {"name": "Devstral 24B (Mistral, Programmieren)", "gb": 14, "ram": 32,
                     "info": "fuer Programmier-Aufgaben ueber mehrere Dateien"},
}
CODING = ("qwen3-coder:30b", "devstral:24b", "qwen3.6:35b", "qwen3.6:27b")   # Vorschlaege fuer das Coding-Modell


class LokalFehler(Exception):
    pass


def adresse_aus(cfg):
    """Einstellung 'ollama_adresse' -> Basisadresse ohne Pfad (leer = dieser Rechner)."""
    roh = str((cfg or {}).get("ollama_adresse") or "").strip().rstrip("/")
    if not roh:
        return ADRESSE
    if "://" not in roh:
        roh = "http://" + roh
    if roh.count(":") == 1:                      # kein Port angegeben
        roh += ":11434"
    for ende in ("/v1/chat/completions", "/v1", "/api/chat", "/api"):
        if roh.endswith(ende):
            roh = roh[: -len(ende)]
    return roh


def anzeige(modell):
    m = MODELLE[modell]
    return f"{m['name']} - ab {m['ram']} GB RAM, {m['gb']} GB Download"


def arbeitsspeicher_gb():
    try:
        import psutil

        return round(psutil.virtual_memory().total / 1024 ** 3)
    except Exception:
        return 0


def vorschlag(ram_gb=None):
    """Das groesste Modell, das zum Arbeitsspeicher passt (Gemma bevorzugt wegen Deutsch)."""
    ram = arbeitsspeicher_gb() if ram_gb is None else ram_gb
    if ram >= 64:
        return "qwen4:35b-a3b"
    if ram >= 48:
        return "qwen3.6:35b"
    if ram >= 32:
        return "gemma4:26b"
    if ram >= 24:
        return "gemma4:12b"
    if ram >= 16:
        return "gemma4:e4b"
    return "qwen3.5:4b"


def laeuft(http=requests, adresse=ADRESSE):
    """Version von Ollama oder None, wenn es nicht installiert/gestartet ist."""
    try:
        r = http.get(adresse + "/api/version", timeout=3)
        return r.json().get("version") if r.status_code == 200 else None
    except Exception:
        return None


def vorhandene(http=requests, adresse=ADRESSE):
    """Namen der bereits geladenen Modelle."""
    r = http.get(adresse + "/api/tags", timeout=10)
    r.raise_for_status()
    return [m.get("name") or m.get("model") for m in r.json().get("models", [])]


def ist_vorhanden(modell, liste):
    return modell in liste or (":" not in modell and f"{modell}:latest" in liste)


def laden(modell, fortschritt=lambda text: None, http=requests, adresse=ADRESSE):
    """Laedt ein Modell ueber Ollama (kann je nach Groesse einige Minuten dauern)."""
    if modell not in MODELLE:
        raise LokalFehler("Dieses Modell kenne ich nicht.")
    if not laeuft(http, adresse):
        raise LokalFehler("Ollama laeuft nicht. Bitte von ollama.com installieren und starten.")
    letzte = None
    with http.post(adresse + "/api/pull", json={"model": modell, "stream": True}, stream=True, timeout=(10, 3600)) as r:
        if r.status_code != 200:
            raise LokalFehler(f"Ollama meldet Fehler {r.status_code}.")
        for zeile in r.iter_lines():
            if not zeile:
                continue
            daten = json.loads(zeile)
            if daten.get("error"):
                raise LokalFehler(f"Ollama: {daten['error']}")
            gesamt, fertig = daten.get("total"), daten.get("completed")
            if gesamt and fertig is not None:
                prozent = int(fertig * 100 / gesamt)
                if prozent != letzte:
                    letzte = prozent
                    fortschritt(f"{MODELLE[modell]['name']} wird geladen ... {prozent} %")
            if daten.get("status") == "success":
                fortschritt(f"{MODELLE[modell]['name']} ist bereit.")
                return True
    raise LokalFehler("Der Download wurde abgebrochen.")


# ================================================================ Gespraech ueber Ollamas eigene Schnittstelle (/api/chat)
# Gegenueber der OpenAI-kompatiblen Schnittstelle: "think": false wirkt sicher, keep_alive haelt das Modell im Speicher
# (kein Neuladen nach 5 Minuten Pause) und num_ctx gibt genug Platz fuer Jarvis' Anweisung samt Werkzeugen.

def kontext_laenge(ram_gb=None, entfernt=False):
    """Jarvis' Anweisung samt Werkzeug-Liste braucht rund 9.000 Token - darunter wuerden Werkzeuge abgeschnitten.
    entfernt=True: Ollama laeuft auf einem anderen Rechner (dessen Speicher kennen wir nicht, meist ein starker)."""
    ram = arbeitsspeicher_gb() if ram_gb is None else ram_gb
    return 32768 if (entfernt or ram >= 32) else 16384


def _nach_ollama(nachrichten):
    """OpenAI-Nachrichten -> Ollama-Nachrichten (Bilder, Werkzeug-Aufrufe und -Ergebnisse umwandeln)."""
    namen, ergebnis = {}, []
    for n in nachrichten:
        rolle, inhalt = n.get("role"), n.get("content")
        neu = {"role": rolle}
        if isinstance(inhalt, list):
            texte, bilder = [], []
            for teil in inhalt:
                if teil.get("type") == "text":
                    texte.append(teil.get("text", ""))
                elif teil.get("type") == "image_url":
                    url = (teil.get("image_url") or {}).get("url", "")
                    if "," in url:
                        bilder.append(url.split(",", 1)[1])
            neu["content"] = "\n".join(texte)
            if bilder:
                neu["images"] = bilder
        else:
            neu["content"] = inhalt or ""
        if rolle == "assistant" and n.get("tool_calls"):
            aufrufe = []
            for a in n["tool_calls"]:
                f = a.get("function", {})
                namen[a.get("id")] = f.get("name")
                try:
                    argumente = json.loads(f.get("arguments") or "{}")
                except ValueError:
                    argumente = {}
                aufrufe.append({"function": {"name": f.get("name"), "arguments": argumente}})
            neu["tool_calls"] = aufrufe
        if rolle == "tool":
            neu["tool_name"] = namen.get(n.get("tool_call_id"), n.get("name", ""))
        ergebnis.append(neu)
    return ergebnis


def _von_ollama(nachricht):
    """Ollama-Antwort -> OpenAI-Form, wie der Rest von Jarvis sie erwartet."""
    aus = {"role": "assistant", "content": nachricht.get("content") or ""}
    aufrufe = []
    for i, a in enumerate(nachricht.get("tool_calls") or []):
        f = a.get("function", {})
        argumente = f.get("arguments")
        aufrufe.append({"id": f"ollama_{i}", "type": "function",
                        "function": {"name": f.get("name"),
                                     "arguments": argumente if isinstance(argumente, str) else json.dumps(argumente or {})}})
    if aufrufe:
        aus["tool_calls"] = aufrufe
    return aus


def chat(modell, nachrichten, werkzeuge=None, nachdenken=False, http=requests, adresse=ADRESSE, zeitlimit=180,
         ram_gb=None):
    nutzlast = {"model": modell, "messages": _nach_ollama(nachrichten), "stream": False, "think": bool(nachdenken),
                "keep_alive": "60m",
                "options": {"num_ctx": kontext_laenge(ram_gb, entfernt=not any(x in adresse for x in ("localhost", "127.0.0.1")))}}
    if werkzeuge:
        nutzlast["tools"] = werkzeuge
    try:
        r = http.post(adresse + "/api/chat", json=nutzlast, timeout=(10, zeitlimit))
        if r.status_code == 400 and "think" in (r.text or "").lower():
            nutzlast.pop("think")                         # Modell ohne Denk-Modus: einfach ohne fragen
            r = http.post(adresse + "/api/chat", json=nutzlast, timeout=(10, zeitlimit))
    except requests.exceptions.ConnectionError:
        raise LokalFehler("Ollama ist nicht erreichbar. Bitte Ollama starten (oder unter ollama.com installieren).")
    except requests.exceptions.Timeout:
        raise LokalFehler("Die lokale KI hat zu lange gebraucht. Ein kleineres Modell waehlen oder kurz warten.")
    if r.status_code == 404:
        raise LokalFehler("MODELL_FEHLT")
    if r.status_code != 200:
        raise LokalFehler(f"Ollama meldet Fehler {r.status_code}: {(r.text or '')[:300]}")
    return _von_ollama(r.json().get("message") or {})
