"""Lokale Jarvis-Stimme (Beta): Qwen3-TTS auf der eigenen Grafikkarte, nur auf 127.0.0.1 erreichbar.

Zwei Wege mit derselben Schnittstelle:
  - Mac mit Apple-Chip: MLX (mlx-audio, Modelle mlx-community/...-bf16) - wie im Gemini-Handoff, nur stabiler:
    Vorlage einmal geladen, Sprache Deutsch fest eingestellt (lang_code), nur 127.0.0.1.
  - Windows/Linux mit NVIDIA: PyTorch (qwen-tts).

Laeuft in einer EIGENEN Python-Umgebung (PyTorch + qwen-tts, mehrere GB) neben Jarvis - nicht in Jarvis selbst.
Jarvis startet das Programm (qwen_stimme.starten) und holt jeden Satz per POST /speak als WAV.

Stimme: Vorlage = eine SELBST ENTWORFENE Stimme (Qwen3-TTS VoiceDesign aus einer Textbeschreibung), nie die Aufnahme
einer echten Person. Ohne Vorlage entwirft das Programm sie beim ersten Start selbst (--entwerfen).

Aufruf:  python qwen_server.py --ordner <Datenordner> [--port 8008] [--entwerfen]
  <Datenordner>/vorlage.wav + vorlage.txt   Stimmvorlage und ihr Text
  <Datenordner>/beschreibung.txt            Beschreibung fuers Entwerfen (sonst die eingebaute)
  <Datenordner>/server.log                  Protokoll
"""
import argparse
import io
import json
import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MLX = sys.platform == "darwin"
BASIS = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16" if MLX else "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
ENTWURF = "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-bf16" if MLX else "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
VORLAGE_TEXT = ("Natürlich, Sir. Das war zweifellos ein mutiger Plan – ich halte die Notfall-Wiederherstellung "
                "dennoch sicherheitshalber bereit.")
BESCHREIBUNG = ("A grounded, poised male baritone in his early 40s with a crisp, resonant chest tone and clean "
                "articulation. Subtle British cadence with dry, unhurried pacing. Polite and deadpan, carrying faint wry "
                "amusement and understated dry humor beneath a calm, controlled exterior. Steady low pitch, restrained "
                "intonation, zero theatrical exaggeration.")
MAX_ZEICHEN = 1200

ZUSTAND = {"bereit": False, "phase": "startet", "geraet": "", "fehler": "", "saetze": 0, "sekunden": 0.0}
SPERRE = threading.Lock()
MODELL = {}


def protokoll(ordner, text):
    zeile = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}"
    print(zeile, flush=True)
    try:
        with open(os.path.join(ordner, "server.log"), "a", encoding="utf-8") as f:
            f.write(zeile + "\n")
    except OSError:
        pass


def _laden(name):
    if MLX:
        from mlx_audio.tts.utils import load_model

        ZUSTAND["geraet"] = "Apple-Chip (MLX)"
        return load_model(name)
    import torch
    from qwen_tts import Qwen3TTSModel

    if torch.cuda.is_available():
        geraet, dtype = "cuda:0", torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    else:
        geraet, dtype = "cpu", torch.float32
    ZUSTAND["geraet"] = (torch.cuda.get_device_name(0) if geraet != "cpu" else "Prozessor (langsam)")
    return Qwen3TTSModel.from_pretrained(name, device_map=geraet, dtype=dtype, attn_implementation="sdpa")


def wav_bytes(audio, rate):
    import numpy as np
    import soundfile as sf

    puffer = io.BytesIO()
    sf.write(puffer, np.asarray(audio, dtype="float32").reshape(-1), rate, format="WAV", subtype="PCM_16")
    return puffer.getvalue()


def entwerfen(ordner):
    """Stimmvorlage aus der Beschreibung erzeugen (VoiceDesign), speichern, Modell wieder freigeben."""
    import soundfile as sf

    ZUSTAND["phase"] = "entwirft Stimme"
    beschreibung = BESCHREIBUNG
    pfad_b = os.path.join(ordner, "beschreibung.txt")
    if os.path.exists(pfad_b):
        beschreibung = open(pfad_b, encoding="utf-8").read().strip() or BESCHREIBUNG
    protokoll(ordner, "Entwerfe die Stimme (einmalig) ...")
    modell = _laden(ENTWURF)
    if MLX:
        import numpy as np

        ergebnisse = list(modell.generate_voice_design(text=VORLAGE_TEXT, instruct=beschreibung, language="German"))
        audio = np.concatenate([np.asarray(r.audio, dtype=np.float32).reshape(-1) for r in ergebnisse])
        sf.write(os.path.join(ordner, "vorlage.wav"), audio, ergebnisse[0].sample_rate)
    else:
        wavs, rate = modell.generate_voice_design(text=VORLAGE_TEXT, language="German", instruct=beschreibung)
        sf.write(os.path.join(ordner, "vorlage.wav"), wavs[0], rate)
    with open(os.path.join(ordner, "vorlage.txt"), "w", encoding="utf-8") as f:
        f.write(VORLAGE_TEXT)
    del modell
    try:
        import torch

        torch.cuda.empty_cache()
    except Exception:
        pass
    protokoll(ordner, "Stimme entworfen: vorlage.wav")


def vorbereiten(ordner, darf_entwerfen, basis=BASIS):
    try:
        vorlage = os.path.join(ordner, "vorlage.wav")
        if not os.path.exists(vorlage):
            if not darf_entwerfen:
                raise RuntimeError("Keine Stimmvorlage (vorlage.wav). In Jarvis 'Stimme entwerfen' waehlen.")
            entwerfen(ordner)
        text_pfad = os.path.join(ordner, "vorlage.txt")
        text = open(text_pfad, encoding="utf-8").read().strip() if os.path.exists(text_pfad) else VORLAGE_TEXT
        ZUSTAND["phase"] = "laedt Modell"
        protokoll(ordner, "Lade Qwen3-TTS ...")
        modell = _laden(basis)
        ZUSTAND["phase"] = "bereitet Stimme vor"
        MODELL["modell"] = modell
        if MLX:
            from mlx_audio.utils import load_audio

            MODELL["vorlage"] = (load_audio(vorlage, sample_rate=modell.sample_rate), text)   # einmal statt pro Satz
        else:
            MODELL["vorlage"] = modell.create_voice_clone_prompt(ref_audio=vorlage, ref_text=text)
        with SPERRE:                                       # Aufwaermen: der erste Satz ist sonst langsam
            _erzeugen("Bereit.")
        ZUSTAND.update(bereit=True, phase="bereit")
        protokoll(ordner, f"Bereit auf {ZUSTAND['geraet']}")
    except Exception as e:
        ZUSTAND.update(bereit=False, phase="fehler", fehler=f"{type(e).__name__}: {e}"[:300])
        protokoll(ordner, "Fehler: " + traceback.format_exc())


def _erzeugen(text):
    """Text -> (audio float32, rate) mit der vorbereiteten Stimme."""
    modell = MODELL["modell"]
    if MLX:
        import numpy as np

        ref_audio, ref_text = MODELL["vorlage"]
        ergebnisse = list(modell.generate(text=text, ref_audio=ref_audio, ref_text=ref_text, lang_code="German"))
        if not ergebnisse:
            raise RuntimeError("kein Ton erzeugt")
        audio = np.concatenate([np.asarray(r.audio, dtype=np.float32).reshape(-1) for r in ergebnisse])
        return audio, ergebnisse[0].sample_rate
    wavs, rate = modell.generate_voice_clone(text=text, language="German", voice_clone_prompt=MODELL["vorlage"])
    return wavs[0], rate


def sprechen(text):
    with SPERRE:
        start = time.time()
        audio, rate = _erzeugen(text)
        ZUSTAND["saetze"] += 1
        ZUSTAND["sekunden"] = round(time.time() - start, 2)
    return wav_bytes(audio, rate)


class Anfrage(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _antwort(self, code, daten, typ="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def do_GET(self):
        if self.path == "/status":
            return self._antwort(200, json.dumps(ZUSTAND).encode())
        self._antwort(404, b"{}")

    def do_POST(self):
        if self.path != "/speak":
            return self._antwort(404, b"{}")
        if not ZUSTAND["bereit"]:
            return self._antwort(503, json.dumps(ZUSTAND).encode())
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
            text = str(json.loads(self.rfile.read(min(laenge, 20000)) or b"{}").get("text") or "").strip()
        except (ValueError, AttributeError):
            return self._antwort(400, b'{"fehler": "kein Text"}')
        if not text:
            return self._antwort(400, b'{"fehler": "kein Text"}')
        try:
            self._antwort(200, sprechen(text[:MAX_ZEICHEN]), "audio/wav")
        except Exception as e:
            self._antwort(500, json.dumps({"fehler": f"{type(e).__name__}: {e}"[:300]}).encode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ordner", required=True)
    ap.add_argument("--port", type=int, default=8008)
    ap.add_argument("--entwerfen", action="store_true", help="ohne Vorlage die Stimme selbst entwerfen")
    ap.add_argument("--eltern", type=int, default=0, help="beenden, wenn dieser Prozess (Jarvis) endet")
    ap.add_argument("--modell", default=BASIS)
    a = ap.parse_args()
    os.makedirs(a.ordner, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Anfrage)   # nur dieser PC
    threading.Thread(target=vorbereiten, args=(a.ordner, a.entwerfen, a.modell), daemon=True).start()
    if a.eltern:
        def wachen():
            while True:
                time.sleep(5)
                if not _lebt(a.eltern):
                    os._exit(0)
        threading.Thread(target=wachen, daemon=True).start()
    protokoll(a.ordner, f"Sprachserver auf 127.0.0.1:{a.port}")
    server.serve_forever()


def _lebt(pid):
    if sys.platform == "win32":
        import ctypes

        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259                                        # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


if __name__ == "__main__":
    main()
