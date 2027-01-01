"""Erzeugt die Bilder des Installers im HUD-Stil (installer/wizard_*.bmp).

Aufruf: python tools/installer_bilder.py NAME   (z. B. Jarvis)  - danach die BMPs einchecken.
Braucht Pillow und eine Schrift (Inter oder DejaVu). Modern-Wizard: grosses Bild 164x314, kleines 55x55,
jeweils zusaetzlich in doppelter Groesse fuer hohe Bildschirmaufloesungen.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

GRUND = (4, 11, 18)
AKZENT = (64, 209, 255)
RAND = (29, 71, 99)
LEISE = (127, 163, 184)
ZIEL = Path(__file__).resolve().parent.parent / "installer"


def schrift(groesse, fett=False):
    kandidaten = ["/usr/share/fonts/opentype/inter/Inter-SemiBold.otf" if fett else "/usr/share/fonts/opentype/inter/Inter-Regular.otf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if fett else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                  "C:/Windows/Fonts/segoeuib.ttf" if fett else "C:/Windows/Fonts/segoeui.ttf"]
    for k in kandidaten:
        if Path(k).exists():
            return ImageFont.truetype(k, groesse)
    return ImageFont.load_default()


def ring(d, mx, my, r, s):
    """HUD-Ring wie im Programm: gepunkteter Aussenring, unterbrochene Boegen, Kern."""
    for w in range(0, 360, 8):
        d.arc((mx - r, my - r, mx + r, my + r), w, w + 2, fill=AKZENT, width=max(1, s))
    r2 = int(r * 0.78)
    for a, e in ((0, 70), (100, 40), (170, 95), (290, 45)):
        d.arc((mx - r2, my - r2, mx + r2, my + r2), a, a + e, fill=AKZENT, width=3 * s)
    r3 = int(r * 0.55)
    d.ellipse((mx - r3, my - r3, mx + r3, my + r3), outline=RAND, width=s)
    r4 = int(r * 0.24)
    d.ellipse((mx - r4, my - r4, mx + r4, my + r4), fill=AKZENT)


def gross(name, s):
    b, h = 164 * s, 314 * s
    bild = Image.new("RGB", (b, h), GRUND)
    d = ImageDraw.Draw(bild)
    ring(d, b // 2, 110 * s, 58 * s, s)
    text = " ".join(name.upper())
    f = schrift(20 * s, fett=True)
    w = d.textlength(text, font=f)
    d.text(((b - w) / 2, 192 * s), text, font=f, fill=(230, 246, 255))
    f2 = schrift(11 * s)
    unter = "Dein lokaler KI-Assistent"
    w2 = d.textlength(unter, font=f2)
    d.text(((b - w2) / 2, 226 * s), unter, font=f2, fill=LEISE)
    return bild


def klein(s):
    g = 55 * s
    bild = Image.new("RGB", (g, g), GRUND)
    ring(ImageDraw.Draw(bild), g // 2, g // 2, 24 * s, s)
    return bild


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "Jarvis"
    for s in (1, 2):
        gross(name, s).save(ZIEL / f"wizard_gross_{s * 100}.bmp")
        klein(s).save(ZIEL / f"wizard_klein_{s * 100}.bmp")
    print("Bilder geschrieben nach", ZIEL)


if __name__ == "__main__":
    main()
