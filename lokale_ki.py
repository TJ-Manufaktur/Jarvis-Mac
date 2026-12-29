"""Lokale KI ueber Ollama (Qwen, Gemma): Modellauswahl passend zum Arbeitsspeicher, Download, Pruefung.

Ollama ist ein eigenes, kostenloses Programm (ollama.com) und laeuft auf dem eigenen Rechner. Jarvis spricht es ueber
http://localhost:11434 an - Fragen verlassen den Rechner dann nicht. Auf Macs mit Apple-Chip laeuft das besonders gut,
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
}


class LokalFehler(Exception):
    pass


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
