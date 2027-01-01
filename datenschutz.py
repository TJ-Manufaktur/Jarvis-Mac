"""Datenschutz-Uebersicht: was Jarvis ueber dich gespeichert hat, wo es liegt und was ins Internet geht."""

import json
from pathlib import Path


def _json(pfad, standard):
    try:
        return json.loads(Path(pfad).read_text(encoding="utf-8"))
    except Exception:
        return standard


def _anzahl_text(n, einzahl, mehrzahl):
    return f"{n} {einzahl if n == 1 else mehrzahl}"


def lokale_daten(daten_ordner, memory_pfad, cfg):
    """Liste von Kategorien: {'id', 'name', 'was', 'umfang', 'dateien': [Pfade]}. Nur Kategorien mit Inhalt."""
    o = Path(daten_ordner)
    kategorien = []

    def dazu(kid, name, was, umfang, dateien):
        dateien = [Path(d) for d in dateien if Path(d).exists()]
        if dateien:
            kategorien.append({"id": kid, "name": name, "was": was, "umfang": umfang, "dateien": dateien})

    gedaechtnis = [memory_pfad] + sorted(o.glob("gedaechtnis_*.json"))
    fakten = sum(len(_json(p, [])) for p in gedaechtnis if Path(p).exists())
    dazu("gedaechtnis", "Gedaechtnis", "Was Jarvis sich ueber dich und andere Profile gemerkt hat (Fakten, Vorlieben).",
         _anzahl_text(fakten, "Eintrag", "Eintraege"), gedaechtnis)
    gespraeche = sorted((o / "gespraeche").glob("*/*.json")) if (o / "gespraeche").exists() else []
    dazu("gespraeche", "Fruehere Gespraeche", "Text deiner gespeicherten Gespraeche (pro Profil, nie Gast, Boxen oder "
         "Twitch). Einstellbar in der Leiste unter Gespraeche.", _anzahl_text(len(gespraeche), "Gespraech", "Gespraeche"),
         gespraeche)
    erinnerungen = _json(o / "erinnerungen.json", [])
    dazu("erinnerungen", "Timer, Wecker, Erinnerungen", "Was gestellt ist.",
         _anzahl_text(len(erinnerungen), "Eintrag", "Eintraege"), [o / "erinnerungen.json"])
    listen = _json(o / "listen.json", {})
    dazu("listen", "Listen", "Einkaufsliste, To-do-Liste, Notizen.",
         _anzahl_text(sum(len(v) for v in listen.values()) if isinstance(listen, dict) else 0, "Eintrag", "Eintraege"),
         [o / "listen.json"])
    ablage = _json(o / "ablage.json", {})
    dazu("ablage", "Ablageorte", "'Wo habe ich ... hingelegt' - gemerkte Orte.",
         _anzahl_text(sum(len(v) for v in ablage.values()), "Ort", "Orte"), [o / "ablage.json"])
    profile = _json(o / "profile.json", {})
    liste = profile.get("profile", []) if isinstance(profile, dict) else []
    stimmen = sum(1 for p in liste if p.get("abdruecke"))
    dazu("profile", "Stimmprofile", "Namen, persoenliche Einstellungen und Stimmabdruecke (Zahlen, keine Aufnahmen).",
         f"{_anzahl_text(len(liste), 'Profil', 'Profile')}, {_anzahl_text(stimmen, 'Stimmabdruck', 'Stimmabdruecke')}",
         [o / "profile.json"])
    anmeldungen = [o / n for n in ("spotify_token.json", "chatgpt_token.json", "twitch_token.json", "postfach_zugang.json",
                                   "kalender_zugang.json", "kalender_google_token.json", "google_client.json")]
    anmeldungen += sorted((o / "kalender").glob("**/*.json")) if (o / "kalender").exists() else []
    dazu("anmeldungen", "Anmeldungen", "Zugaenge zu Spotify, ChatGPT, Twitch, Kalender und Postfach (verschluesselt bzw. "
         "nur fuer diesen PC).", _anzahl_text(sum(1 for d in anmeldungen if d.exists()), "Zugang", "Zugaenge"), anmeldungen)
    dazu("boxen", "Jarvis-Boxen", "Gekoppelte Boxen (Name, Raum, Pruefwert des Schluessels).",
         _anzahl_text(len(_json(o / "boxen.json", {}).get("boxen", {})), "Box", "Boxen"), [o / "boxen.json"])
    dazu("protokoll", "Fehlerprotokoll", "Technische Meldungen fuer die Fehlersuche (kann Teile von Fragen enthalten).",
         "", [o / "jarvis_fehler.log", o / "ausbau_protokoll.log"] + sorted((o / "fehlerberichte").glob("*.zip")))
    persoenlich = [k for k in ("routinen", "radio_favoriten", "wetter_ort", "anrede", "eigene_persoenlichkeit")
                   if cfg.get(k)]
    if persoenlich:
        kategorien.append({"id": "einstellungen", "name": "Persoenliche Einstellungen",
                           "was": "Routinen, Lieblingssender, Wetter-Ort, Anrede, eigene Persoenlichkeit.",
                           "umfang": ", ".join(persoenlich), "dateien": []})
    return kategorien


def ins_internet(cfg):
    """Was Jarvis an Dienste im Internet schickt - abhaengig von den Einstellungen."""
    anbieter = {"gemini": "Google Gemini", "openrouter": "OpenRouter", "openai": "OpenAI", "claude_abo": "Anthropic (Claude)",
                "chatgpt_abo": "OpenAI (ChatGPT-Abo)", "ollama": None}.get(cfg.get("anbieter"), cfg.get("anbieter"))
    zeilen = []
    if anbieter:
        zeilen.append(f"Deine Fragen und der Gespraechsverlauf gehen an die KI ({anbieter}). Lokale Befehle (Timer, "
                      "Rechnen, Radio, Listen ...) nicht.")
    else:
        zeilen.append("Die KI laeuft lokal (Ollama) - Fragen verlassen den PC nicht.")
    stufe = cfg.get("stt_stufe", "google")
    zeilen.append("Gesprochenes wird lokal erkannt - Aufnahmen verlassen den PC nicht." if stufe in ("klein", "genau") else
                  "Gesprochene Saetze gehen zur Erkennung an Google.")
    zeilen.append("Antworten werden mit der Microsoft-Online-Stimme vorgelesen (der Antworttext geht an Microsoft).")
    zeilen.append("Wetter (Open-Meteo), Nachrichten, Radio- und Podcastverzeichnis bekommen nur den Ort bzw. Suchbegriff.")
    if cfg.get("ha_url"):
        zeilen.append("Home Assistant laeuft bei dir zu Hause - Befehle bleiben im Heimnetz.")
    return zeilen
