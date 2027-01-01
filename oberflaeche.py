"""Aussehen im HUD-Stil: Farben, Knoepfe, HUD-Ring (Canvas) und das Update-Fenster.

Der HudRing zeichnet seine Teile EINMAL und bewegt danach nur Winkel (itemconfigure), und nur solange er etwas
anzeigt (hoert/denkt/spricht, Fortschritt). Im Ruhezustand oder im ausgeblendeten Fenster laeuft kein Takt.
"""
import re
import tkinter as tk

import customtkinter as ctk

F = {
    "grund": "#040b12", "leiste": "#06101a", "seite": "#050e16", "flaeche": "#081722", "karte": "#0a1a27",
    "linie": "#12324a", "rand": "#1d4763", "text": "#e6f6ff", "text2": "#b7d4e4", "leise": "#7fa3b8",
    "akzent": "#40d1ff", "akzent_hover": "#7fe1ff", "auf_akzent": "#04121c", "blase": "#0f2a3c",
    "stopp": "#2a0f0d", "stopp_rand": "#6b2a26", "stopp_text": "#ffb3aa", "ok": "#5fe0a0",
}
import sys

if sys.platform == "darwin":   # macOS: Systemschrift und Menlo statt Segoe UI / Consolas
    SCHRIFT, MONO = "Helvetica Neue", "Menlo"
else:
    SCHRIFT, MONO = "Segoe UI", "Consolas"

ZUSTAND_TEXT = {"bereit": "BEREIT", "hoert": "HOERT ZU", "denkt": "DENKT", "spricht": "SPRICHT", "offline": "OFFLINE"}


def akzent(cfg=None):
    wert = str((cfg or {}).get("akzentfarbe") or F["akzent"])
    return wert if re.fullmatch(r"#[0-9a-fA-F]{6}", wert) else F["akzent"]


def knopf(eltern, text, befehl, art="zweit", breite=None, hoehe=36, **extra):
    """art: haupt (Akzent), zweit (Rand), chip (klein, rund), gefahr (Stopp), leise (ohne Rand)."""
    stile = {
        "haupt": dict(fg_color=F["akzent"], hover_color=F["akzent_hover"], text_color=F["auf_akzent"], border_width=0),
        "zweit": dict(fg_color="transparent", hover_color=F["karte"], text_color=F["text2"], border_width=1,
                      border_color=F["rand"]),
        "chip": dict(fg_color=F["seite"], hover_color=F["karte"], text_color=F["text2"], border_width=1,
                     border_color=F["linie"], corner_radius=15),
        "gefahr": dict(fg_color=F["stopp"], hover_color="#3d1512", text_color=F["stopp_text"], border_width=1,
                       border_color=F["stopp_rand"]),
        "leise": dict(fg_color="transparent", hover_color=F["karte"], text_color=F["text2"], border_width=0),
    }
    opt = dict(corner_radius=8, font=(SCHRIFT, 12))
    opt.update(stile.get(art, stile["zweit"]))
    opt.update(extra)
    k = ctk.CTkButton(eltern, text=text, command=befehl, height=hoehe, **opt)
    if breite:
        k.configure(width=breite)
    return k


def karte(eltern, **extra):
    opt = dict(fg_color="transparent", border_width=1, border_color=F["linie"], corner_radius=10)
    opt.update(extra)
    return ctk.CTkFrame(eltern, **opt)


def ueberschrift(eltern, text):
    return ctk.CTkLabel(eltern, text=text.upper(), font=(MONO, 11), text_color=F["leise"], anchor="w")


class HudRing(getattr(tk, "Canvas", object)):   # getattr: Selbsttest ohne echtes Tk
    """Kleiner HUD-Ring. setze(zustand) fuer Hoeren/Denken/Sprechen, fortschritt(0..100 | None) fuer Updates."""

    TAKT_MS = 60

    def __init__(self, eltern, groesse=176, farbe=None, hintergrund=None, mitte_text=False):
        bg = hintergrund or F["seite"]
        super().__init__(eltern, width=groesse, height=groesse, bg=bg, highlightthickness=0, bd=0)
        self.g, self.farbe = groesse, farbe or F["akzent"]
        self.zustand, self.prozent, self.winkel, self._laeuft = "bereit", None, 0.0, False
        m, s = groesse / 2, groesse / 176
        r = lambda x: (m - x * s, m - x * s, m + x * s, m + x * s)
        self._fort_grund = self.create_oval(*r(82), outline=F["linie"], width=max(1, 5 * s))
        self._fort = self.create_arc(*r(82), start=90, extent=0, style="arc", outline=self.farbe, width=max(2, 5 * s))
        self._punkte = self.create_oval(*r(74), outline=self.farbe, width=1, dash=(2, 6))
        self._boegen = [self.create_arc(*r(62), start=a, extent=e, style="arc", outline=self.farbe, width=max(2, 3 * s))
                        for a, e in ((0, 70), (100, 40), (170, 95), (290, 45))]
        self.create_oval(*r(48), outline=F["rand"], width=1)
        self.create_oval(*r(30), fill="#0b2636", outline="")
        self._kern = self.create_oval(*r(15), fill=self.farbe, outline="")
        self._text = self.create_text(m, m, text="", fill=F["text"], font=(SCHRIFT, int(26 * s), "normal")) \
            if mitte_text else None
        self.fortschritt(None)
        self.setze("bereit")

    def setze(self, zustand):
        self.zustand = zustand if zustand in ZUSTAND_TEXT else "bereit"
        farbe = "#ff6e5f" if self.zustand == "offline" else self.farbe
        for b in self._boegen + [self._fort]:
            self.itemconfigure(b, outline=farbe)
        self.itemconfigure(self._punkte, outline=farbe)
        self.itemconfigure(self._kern, fill=farbe)
        self._takt_starten()

    def fortschritt(self, prozent):
        self.prozent = None if prozent is None else max(0.0, min(100.0, float(prozent)))
        sichtbar = "normal" if self.prozent is not None else "hidden"
        self.itemconfigure(self._fort_grund, state=sichtbar)
        self.itemconfigure(self._fort, state=sichtbar, extent=-3.6 * (self.prozent or 0))
        self.itemconfigure(self._kern, state="hidden" if (self._text and self.prozent is not None) else "normal")
        if self._text:
            self.itemconfigure(self._text, text="" if self.prozent is None else f"{int(self.prozent)} %")
        self._takt_starten()

    def _bewegt(self):
        return self.zustand in ("hoert", "denkt", "spricht") or self.prozent is not None

    def _takt_starten(self):
        if not self._laeuft and self._bewegt():
            self._laeuft = True
            self.after(self.TAKT_MS, self._takt)

    def _takt(self):
        if not self.winfo_exists():
            return
        if not self._bewegt() or not self.winfo_viewable():
            self._laeuft = False
            return
        tempo = {"denkt": 7.0, "spricht": 4.0, "hoert": 2.0}.get(self.zustand, 1.5)
        self.winkel = (self.winkel + tempo) % 360
        for b, a in zip(self._boegen, (0, 100, 170, 290)):
            self.itemconfigure(b, start=(a + self.winkel) % 360)
        self.after(self.TAKT_MS, self._takt)


class UpdateFenster(getattr(ctk, "CTkToplevel", object)):
    """Kleines Fenster mit HUD-Ring: der Aussenring zeigt den Fortschritt. melden(text) nimmt die Statuszeilen
    des Updaters ("... 42 %") entgegen, schritt(i) setzt Laden/Pruefen/Installieren/Neustart."""

    SCHRITTE = ("Laden", "Pruefen", "Installieren", "Neustart")

    def __init__(self, eltern, name, von, nach, farbe=None):
        super().__init__(eltern)
        self.title(f"{name} Update")
        self.configure(fg_color=F["grund"])
        self.resizable(False, False)
        self.geometry("440x540")
        self.attributes("-topmost", True)
        kopf = ctk.CTkFrame(self, fg_color="transparent")
        kopf.pack(fill="x", padx=30, pady=(26, 8))
        ctk.CTkLabel(kopf, text="SYSTEM-UPDATE", font=(MONO, 11), text_color=F["leise"]).pack(side="left")
        ctk.CTkLabel(kopf, text=f"{von} -> {nach}", font=(MONO, 11), text_color=F["leise"]).pack(side="right")
        self.ring = HudRing(self, groesse=250, farbe=farbe, hintergrund=F["grund"], mitte_text=True)
        self.ring.pack(pady=(4, 10))
        self.ring.fortschritt(0)
        ctk.CTkLabel(self, text=f"{name} wird aktualisiert", font=(SCHRIFT, 17, "bold"),
                     text_color=F["text"]).pack()
        self.info = ctk.CTkLabel(self, text="Neue Version wird heruntergeladen.", font=(SCHRIFT, 13),
                                 text_color=F["text2"], wraplength=370)
        self.info.pack(pady=(4, 14))
        leiste = ctk.CTkFrame(self, fg_color="transparent")
        leiste.pack(fill="x", padx=30)
        self._punkte = []
        for i, name_s in enumerate(self.SCHRITTE):
            spalte = ctk.CTkFrame(leiste, fg_color="transparent")
            spalte.pack(side="left", expand=True)
            punkt = ctk.CTkLabel(spalte, text="●", font=(SCHRIFT, 12), text_color=F["rand"])
            punkt.pack()
            schrift = ctk.CTkLabel(spalte, text=name_s, font=(SCHRIFT, 11), text_color=F["leise"])
            schrift.pack()
            self._punkte.append((punkt, schrift))
        knopf(self, "Im Hintergrund weiter", self.withdraw, hoehe=40).pack(fill="x", padx=30, pady=(18, 20))
        self.schritt(0)

    def schritt(self, i, text=None):
        for n, (punkt, schrift) in enumerate(self._punkte):
            aktiv = n <= i
            punkt.configure(text_color=self.ring.farbe if aktiv else F["rand"])
            schrift.configure(text_color=F["text"] if n == i else (F["text2"] if aktiv else F["leise"]))
        if text:
            self.info.configure(text=text)
        if i >= 2:
            self.ring.fortschritt(100)

    def melden(self, text):
        treffer = re.search(r"(\d{1,3})\s*%", str(text))
        if treffer:
            self.ring.fortschritt(int(treffer.group(1)))
        elif text:
            self.info.configure(text=str(text)[:160])
