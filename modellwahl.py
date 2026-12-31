"""Coding-Modell: Bei Fragen rund ums Programmieren nimmt Jarvis ein eigenes, darin starkes KI-Modell,
sonst das normal eingestellte.

Einstellungen:  coding_aktiv (bool), coding_anbieter ("ollama", "claude_abo", ... oder "gleich" = wie normal),
                coding_modell (z. B. "qwen3-coder:30b")
Erkennung ohne KI (schnell, lokal): Stichwoerter, Code-Schnipsel, Fehlermeldungen. Kurze Nachfragen direkt nach einer
Coding-Frage ("und jetzt in JavaScript?") bleiben beim Coding-Modell.
"""
import re

STANDARD_MODELL = "huihui_ai/qwen3.6-abliterated:35b"   # nur unzensierte lokale Modelle
VORSCHLAEGE = {   # Anbieter -> Modell-Vorschlaege (erstes = Standard)
    "ollama": ["huihui_ai/qwen3.6-abliterated:35b", "huihui_ai/qwen3.6-abliterated:27b", "huihui_ai/qwen3-coder-next-abliterated:latest"],
    "claude_abo": ["sonnet", "opus"],
    "openrouter": ["qwen/qwen3-coder", "anthropic/claude-sonnet-4.5"],
    "gemini": ["gemini-3.5-pro"],
}
OHNE_SCHLUESSEL = {"ollama", "claude_abo", "chatgpt_abo"}

# starke Hinweise: ein Treffer reicht
_STARK = re.compile(
    r"```|\btraceback\b|\bstack ?trace\b|\bsyntax ?error\b|\bsegfault\b|"
    r"\b\w+\.(py|js|ts|tsx|jsx|java|kt|cs|cpp|rs|go|rb|php|swift|sql|sh|ps1|ino)\b|"
    r"\b(pip|npm|yarn|pnpm|cargo|gradle|docker|kubectl|git)\s+(install|run|build|push|pull|commit|clone|add|start|init)\b",
    re.I)
# Code-Zeilen und Fehlernamen nur mit genauer Schreibweise (sonst trifft "Import von ..." oder "Terror")
_CODE = re.compile(
    r"(^|\n)\s*(def|class|import|from|return|const|let|var|function|public|private|async|await|if|for|while)\s+[\w(]|"
    r"\b[A-Z][a-zA-Z]*(Error|Exception)\b|\b[a-z_][a-zA-Z0-9_]*\([^)\s]*\)|\)\s*=>|"
    r"\b[a-z_]+\.[a-z_]+\(")
# normale Hinweise: zwei verschiedene noetig (oder einer + Programmiersprache)
_WOERTER = re.compile(
    r"\b(programmier\w*|code|coden|codes|quellcode|skript\w*|script\w*|funktion(en)?|methode\w*|klasse\w*|variable\w*|"
    r"schleife\w*|algorithm\w*|debug\w*|bug\w*|compil\w*|kompil\w*|refactor\w*|api|endpoint\w*|datenbank\w*|"
    r"query|abfrage\w*|regex|regul\w+ ausdr\w*|framework\w*|bibliothek\w*|library|paket\w*|modul\w*|repo\w*|commit\w*|branch\w*|"
    r"merge\w*|pull ?request\w*|deploy\w*|backend|frontend|server\w*|terminal|kommandozeile|shell|programm schreib\w*|"
    r"unit ?test\w*|tests? schreib\w*|typescript|json|yaml|xml|html|css|sql|lint\w*|syntax|parameter|array|liste? sortier\w*|"
    r"objekt\w*|instanz\w*|vererbung|rekursion|thread\w*|async\w*|callback\w*|exception\w*|fehlermeldung\w*|log(datei|s)?)\b",
    re.I)
_SPRACHEN = re.compile(
    r"\b(python|javascript|java|sql|c\+\+|c#|csharp|rust|golang|go-code|kotlin|swift|ruby|php|bash|powershell|lua|"
    r"arduino|esp32|micropython|react|vue|angular|node(\.?js)?|django|flask|fastapi|pyinstaller|swiftui|unity|godot)\b",
    re.I)


def ist_coding(text):
    """True, wenn die Nachricht ums Programmieren geht."""
    t = str(text or "")
    if not t.strip():
        return False
    if _STARK.search(t) or _CODE.search(t):
        return True
    woerter = {m.group(0).lower() for m in _WOERTER.finditer(t)}
    sprache = bool(_SPRACHEN.search(t))
    return len(woerter) >= 2 or (sprache and (len(woerter) >= 1 or len(t) < 200))


def ist_nachfrage(text):
    """Kurze Nachfrage, die sich auf die vorige Antwort bezieht."""
    t = str(text or "").strip().lower()
    if len(t.split()) > 14:
        return False
    return bool(re.match(r"^(und|aber|jetzt|dann|mach|kannst du|bitte|noch|nochmal|gleiche?s?|das gleiche|wie geht das|wie mache ich das|warum|"
                         r"funktioniert|geht|klappt|fehler|ok|okay|super|danke,? (und|aber))\b", t))


def gilt(cfg):
    """Ist ein Coding-Modell eingerichtet und nutzbar? (anderer Anbieter nur ohne Schluessel oder mit demselben)"""
    if not cfg.get("coding_aktiv") or not str(cfg.get("coding_modell") or "").strip():
        return False
    anbieter = coding_anbieter(cfg)
    return anbieter in OHNE_SCHLUESSEL or anbieter == cfg.get("anbieter")


def coding_anbieter(cfg):
    a = str(cfg.get("coding_anbieter") or "gleich")
    return cfg.get("anbieter", "gemini") if a == "gleich" else a


def coding_cfg(cfg):
    return dict(cfg, anbieter=coding_anbieter(cfg), model=str(cfg["coding_modell"]).strip())


def waehlen(cfg, text, vorher_coding=False):
    """-> (cfg fuer diese Anfrage, coding: bool)"""
    if not gilt(cfg):
        return cfg, False
    if ist_coding(text) or (vorher_coding and ist_nachfrage(text)):
        return coding_cfg(cfg), True
    return cfg, False
