"""Lokale KI ueber Ollama (Qwen, Gemma): Modellauswahl passend zum Arbeitsspeicher, Download, Pruefung.

Ollama ist ein eigenes, kostenloses Programm (ollama.com). Standard ist dieser Rechner (http://localhost:11434) - Fragen
verlassen ihn dann nicht. Mit der Einstellung "ollama_adresse" kann Ollama auch auf einem anderen Rechner im Heimnetz laufen
(z. B. einem Mac mit viel Speicher: http://macbook.local:11434). Auf Macs mit Apple-Chip laeuft das besonders gut,
weil Grafik und Arbeitsspeicher gemeinsam genutzt werden.
"""

import re
import json

import requests

ADRESSE = "http://localhost:11434"
DOWNLOAD_SEITE = "https://ollama.com/download"

# NUR unzensierte Modelle (abliterated: das Ablehnen ist aus dem Modell entfernt, Wissen und Faehigkeiten bleiben wie beim
# Original). Alle koennen Werkzeuge (Timer, Licht, Wetter ...) aufrufen. ram = empfohlener Arbeitsspeicher in GB - auswaehlbar
# sind trotzdem alle. Namen genau wie auf ollama.com (geprueft Dezember 2026).
U = "huihui_ai/"
MODELLE = {
    U + "qwen3.5-abliterated:2b": {"name": "Qwen 3.5 winzig, unzensiert", "gb": 2, "ram": 8,
                                   "info": "fuer schwache Rechner"},
    U + "qwen3.5-abliterated:4b": {"name": "Qwen 3.5 klein, unzensiert", "gb": 4, "ram": 8,
                                   "info": "schnell, auch fuer Macs mit 8 GB"},
    U + "gemma-4-abliterated:e2b": {"name": "Gemma 4 klein, unzensiert", "gb": 7, "ram": 8,
                                    "info": "fuer Laptops gebaut, gutes Deutsch"},
    U + "qwen3.5-abliterated:9b": {"name": "Qwen 3.5 mittel, unzensiert", "gb": 7, "ram": 16,
                                   "info": "gute Mischung aus Tempo und Koennen"},
    U + "gemma-4-abliterated:e4b": {"name": "Gemma 4 mittel, unzensiert", "gb": 10, "ram": 16,
                                    "info": "empfohlen ab 16 GB"},
    U + "gemma-4-abliterated:12b": {"name": "Gemma 4 gross, unzensiert", "gb": 8, "ram": 24,
                                    "info": "klueger, braucht mehr Speicher"},
    U + "qwen3.6-abliterated:27b": {"name": "Qwen 3.6 27B, unzensiert", "gb": 17, "ram": 32,
                                    "info": "klug und gruendlich (dicht gebaut)"},
    "hf.co/AtomicChat/Qwen3.8-27B-Uncensored-GGUF:Q4_K_M": {"name": "Qwen 3.8 27B, unzensiert (AtomicChat)", "gb": 17,
                                                            "ram": 32, "info": "neuere Qwen-Generation, mit Bildverstaendnis"},
    U + "gemma-4-abliterated:26b": {"name": "Gemma 4 26B MoE, unzensiert", "gb": 18, "ram": 32,
                                    "info": "gross, aber schnell (nur 4 Mrd. Parameter aktiv)"},
    U + "gemma-4-abliterated:31b": {"name": "Gemma 4 31B, unzensiert", "gb": 20, "ram": 32,
                                    "info": "groesstes dichtes Gemma, sehr gutes Deutsch"},
    U + "qwen3.6-abliterated:35b": {"name": "Qwen 3.6 35B MoE, unzensiert", "gb": 24, "ram": 48,
                                    "info": "stark beim Programmieren und trotzdem schnell"},
    U + "gemma-4-abliterated:48b": {"name": "Gemma 4 48B, unzensiert", "gb": 33, "ram": 64,
                                    "info": "sehr gross, fuer Macs mit 64 GB"},
    U + "Qwen4-abliterated:35b-a3b-UD-Q4_K_M": {"name": "Qwen 4 35B MoE, unzensiert (neuestes)", "gb": 36, "ram": 64,
                                                "info": "neuestes Qwen, braucht ein aktuelles Ollama"},
    U + "qwen3-coder-next-abliterated:latest": {"name": "Qwen3 Coder Next 80B, unzensiert", "gb": 52, "ram": 96,
                                                "info": "Programmier-Spezialist, braucht sehr viel Speicher"},
    U + "qwen3.5-abliterated:122b": {"name": "Qwen 3.5 122B, unzensiert", "gb": 81, "ram": 128,
                                     "info": "das groesste, nur fuer 128 GB"},
}
_UNZENSIERT = re.compile(r"abliterat|uncensor|heretic|obliterat", re.I)


def ist_unzensiert(modell):
    """True fuer unzensierte Modelle (abliterated, uncensored, heretic, obliterated)."""
    return bool(_UNZENSIERT.search(str(modell or "")))
CODING = (U + "qwen3.6-abliterated:35b", U + "qwen3.6-abliterated:27b", U + "qwen3-coder-next-abliterated:latest")   # Vorschlaege fuer das Coding-Modell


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
    """Das groesste unzensierte Modell, das zum Arbeitsspeicher passt (Gemma bevorzugt wegen Deutsch)."""
    ram = arbeitsspeicher_gb() if ram_gb is None else ram_gb
    for grenze, modell in ((64, "Qwen4-abliterated:35b-a3b-UD-Q4_K_M"), (48, "qwen3.6-abliterated:35b"),
                           (32, "gemma-4-abliterated:26b"), (24, "gemma-4-abliterated:12b"), (16, "gemma-4-abliterated:e4b"),
                           (8, "qwen3.5-abliterated:4b")):
        if ram >= grenze:
            return U + modell
    return U + "qwen3.5-abliterated:2b"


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
