"""Lokale Jarvis-Stimme (Beta): Qwen3-TTS auf dem eigenen Rechner.

Mac (Apple-Chip): MLX/mlx-audio in ~/Library/Application Support/Jarvis/qwen_tts, eingerichtet per Terminal-Fenster.
Windows (NVIDIA): PyTorch/qwen-tts, wie unten beschrieben.

Jarvis selbst bleibt klein: PyTorch und qwen-tts kommen in eine eigene Umgebung unter
%LOCALAPPDATA%\\Jarvis\\qwen_tts (uv + Python 3.12, eingerichtet per sichtbarem PowerShell-Fenster). Dort laeuft
sprachserver/qwen_server.py nur auf 127.0.0.1:8008. Jarvis schickt jeden Satz per POST /speak und bekommt WAV.

Stimme: selbst entworfene Vorlage (Qwen VoiceDesign aus einer Beschreibung), nie die Aufnahme einer echten Person.
Ist der Server nicht bereit (startet noch, Fehler), spricht Jarvis diese Antwort mit Florian.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

STIMME = "qwen:jarvis"
PORT = 8008
ADRESSE = f"http://127.0.0.1:{PORT}"
ERSATZ = "de-DE-FlorianMultilingualNeural"
UV_URL = ("https://files.pythonhosted.org/packages/bf/58/06a44d31faa6c149eb8ff52b5f8788a1a7ab49a99600d648c49c96d0f53d/"
          "uv-0.14.0-py3-none-win_amd64.whl")
UV_SHA256 = "bf2aa77b0798ddc74520593c4a89f37deca603761eec08a792587a934f42ecb3"
UV_MAC_URL = ("https://files.pythonhosted.org/packages/4f/b6/53273f03693939d28b735d44d37dadd578187efefab8f91e1b3fdfb5dbfe/"
              "uv-0.14.0-py3-none-macosx_11_0_arm64.whl")
UV_MAC_SHA256 = "facb765f1064d5831935155ff350e181a691aeb57671edac3df03e4fc19c43ee"
IST_MAC = sys.platform == "darwin"
KEIN_FENSTER = 0x08000000
NEUES_FENSTER = 0x00000010

_PROZESS = {"p": None}


def ist_qwen(stimme):
    return str(stimme or "").startswith("qwen:")


def ordner():
    if IST_MAC:
        o = Path.home() / "Library" / "Application Support" / "Jarvis" / "qwen_tts"
    else:
        o = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Jarvis" / "qwen_tts"
    o.mkdir(parents=True, exist_ok=True)
    return o


def python_pfad():
    if IST_MAC:
        return ordner() / "venv" / "bin" / "python"
    return ordner() / "venv" / "Scripts" / "python.exe"


def eingerichtet():
    return python_pfad().exists() and (ordner() / "eingerichtet.txt").exists()


def hat_vorlage():
    return (ordner() / "vorlage.wav").exists()


def server_quelle():
    basis = (getattr(sys, "_MEIPASS", None) or os.environ.get("JARVIS_ORIGINAL")      # auch im umgebauten Kern
             or os.path.dirname(os.path.abspath(__file__)))
    return Path(basis) / "sprachserver" / "qwen_server.py"


EINRICHTEN_PS1 = r"""
$ErrorActionPreference = 'Stop'
$o = $env:JARVIS_QWEN_ORDNER
Set-Location $o
function Schritt($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Pruefen($was) { if ($LASTEXITCODE -ne 0) { throw "$was fehlgeschlagen (Code $LASTEXITCODE)" } }
try {
  Write-Host "Jarvis-Stimme lokal einrichten (Beta). Download ca. 8 bis 12 GB, das dauert eine Weile." -ForegroundColor Yellow
  Schritt "uv (Python-Paketverwaltung) laden"
  Invoke-WebRequest -Uri $env:JARVIS_UV_URL -OutFile "$o\uv.zip" -UseBasicParsing
  $h = (Get-FileHash "$o\uv.zip" -Algorithm SHA256).Hash.ToLower()
  if ($h -ne $env:JARVIS_UV_SHA) { throw "Pruefsumme von uv stimmt nicht - Abbruch." }
  Expand-Archive "$o\uv.zip" -DestinationPath "$o\uv_entpackt" -Force
  Copy-Item (Get-ChildItem "$o\uv_entpackt" -Recurse -Filter uv.exe | Select-Object -First 1).FullName "$o\uv.exe" -Force
  Remove-Item "$o\uv_entpackt" -Recurse -Force; Remove-Item "$o\uv.zip" -Force
  $env:UV_PYTHON_INSTALL_DIR = "$o\python"; $env:UV_CACHE_DIR = "$o\cache"
  Schritt "Python 3.12 und eigene Umgebung"
  & "$o\uv.exe" venv --python 3.12 "$o\venv"; Pruefen "Umgebung anlegen"
  $py = "$o\venv\Scripts\python.exe"
  Schritt "PyTorch fuer NVIDIA-Grafikkarten (gross)"
  & "$o\uv.exe" pip install --python $py torch torchaudio --index-url https://download.pytorch.org/whl/cu128; Pruefen "PyTorch"
  Schritt "Qwen3-TTS"
  $tv = & $py -c "import torch, torchaudio; print('torch==' + torch.__version__); print('torchaudio==' + torchaudio.__version__)"
  Set-Content "$o\festhalten.txt" $tv          # PyTorch mit Grafikkarten-Unterstuetzung nicht ersetzen lassen
  & "$o\uv.exe" pip install --python $py "qwen-tts==0.1.1" soundfile --constraint "$o\festhalten.txt" `
      --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match; Pruefen "qwen-tts"
  & $py -c "import torch; print('Grafikkarte:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'KEINE - es wird sehr langsam')"
  $env:HF_HOME = "$o\hf"
  Schritt "Sprachmodell laden (ca. 4,5 GB)"
  & $py -c "from huggingface_hub import snapshot_download as s; s('Qwen/Qwen3-TTS-12Hz-1.7B-Base')"; Pruefen "Modell"
  if (-not (Test-Path "$o\vorlage.wav")) {
    Schritt "Modell zum Entwerfen der Stimme laden (ca. 4,5 GB, nur einmal noetig)"
    & $py -c "from huggingface_hub import snapshot_download as s; s('Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign')"; Pruefen "Entwurfs-Modell"
  }
  Set-Content "$o\eingerichtet.txt" (Get-Date -Format s)
  Write-Host ""; Write-Host "Fertig. In Jarvis unter Stimme 'Jarvis (lokal, Beta)' waehlen." -ForegroundColor Green
} catch {
  Write-Host ""; Write-Host "FEHLER: $_" -ForegroundColor Red
  Write-Host "Das Protokoll steht oben. Einfach in Jarvis noch einmal 'Einrichten' druecken."
}
Read-Host "Enter druecken zum Schliessen"
"""


EINRICHTEN_MAC = r"""#!/bin/bash
# Jarvis-Stimme lokal einrichten (Mac mit Apple-Chip): uv, Python 3.12, mlx-audio, Qwen3-TTS-Modelle.
O="__ORDNER__"
cd "$O" || exit 1
schritt() { echo; echo "== $1"; }
fehler() { echo; echo "FEHLER: $1"; echo "Einfach in Jarvis noch einmal 'Einrichten' druecken."; read -p "Enter druecken zum Schliessen"; exit 1; }
echo "Jarvis-Stimme lokal einrichten (Beta). Download ca. 8 bis 10 GB, das dauert eine Weile."
[ "$(uname -m)" = "arm64" ] || fehler "Dafuer braucht es einen Mac mit Apple-Chip (M1 oder neuer)."
schritt "uv (Python-Paketverwaltung) laden"
curl -fL -o uv.zip "__UV_URL__" || fehler "Download von uv"
echo "__UV_SHA__  uv.zip" | shasum -a 256 -c - || fehler "Pruefsumme von uv stimmt nicht"
rm -rf uv_entpackt && mkdir uv_entpackt && unzip -q uv.zip -d uv_entpackt || fehler "uv entpacken"
cp "$(find uv_entpackt -name uv -type f | head -1)" ./uv && chmod +x ./uv && rm -rf uv_entpackt uv.zip
export UV_PYTHON_INSTALL_DIR="$O/python" UV_CACHE_DIR="$O/cache" HF_HOME="$O/hf"
schritt "Python 3.12 und eigene Umgebung"
./uv venv --python 3.12 "$O/venv" || fehler "Umgebung anlegen"
schritt "mlx-audio (Qwen3-TTS fuer Apple-Chips)"
./uv pip install --python "$O/venv/bin/python" "mlx-audio==0.6.13" soundfile || fehler "mlx-audio"
schritt "Sprachmodell laden (ca. 4 GB)"
"$O/venv/bin/python" -c "from huggingface_hub import snapshot_download as s; s('mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16')" || fehler "Modell"
if [ ! -f "$O/vorlage.wav" ]; then
  schritt "Modell zum Entwerfen der Stimme laden (ca. 4 GB, nur einmal noetig)"
  "$O/venv/bin/python" -c "from huggingface_hub import snapshot_download as s; s('mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-bf16')" || fehler "Entwurfs-Modell"
fi
date > "$O/eingerichtet.txt"
echo; echo "Fertig. In Jarvis unter Stimme 'Jarvis lokal' waehlen."
read -p "Enter druecken zum Schliessen"
"""


def mac_skript(o):
    return (EINRICHTEN_MAC.replace("__ORDNER__", str(o)).replace("__UV_URL__", UV_MAC_URL)
            .replace("__UV_SHA__", UV_MAC_SHA256))


def einrichten():
    """Oeffnet ein sichtbares Fenster (Terminal bzw. PowerShell), das alles laedt. Kehrt sofort zurueck."""
    if IST_MAC:
        o = ordner()
        (o / "eingerichtet.txt").unlink(missing_ok=True)
        skript = o / "einrichten.command"
        skript.write_text(mac_skript(o), encoding="utf-8")
        skript.chmod(0o755)
        subprocess.Popen(["open", "-a", "Terminal", str(skript)])
        return
    if sys.platform != "win32":
        raise RuntimeError("Die lokale Jarvis-Stimme gibt es auf dem Mac mit Apple-Chip und unter Windows mit NVIDIA.")
    o = ordner()
    (o / "eingerichtet.txt").unlink(missing_ok=True)
    skript = o / "einrichten.ps1"
    skript.write_text(EINRICHTEN_PS1, encoding="utf-8-sig")
    umgebung = dict(os.environ, JARVIS_QWEN_ORDNER=str(o), JARVIS_UV_URL=UV_URL, JARVIS_UV_SHA=UV_SHA256)
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(skript)],
                     env=umgebung, creationflags=NEUES_FENSTER)


def vorlage_uebernehmen(wav_pfad, text):
    """Vorlage von woanders (z. B. jarvis_ref.wav vom Mac) - nur selbst entworfene Stimmen."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Bitte den Satz eintragen, der in der Vorlage gesprochen wird.")
    shutil.copyfile(wav_pfad, ordner() / "vorlage.wav")
    (ordner() / "vorlage.txt").write_text(text, encoding="utf-8")
    stoppen()


def vorlage_loeschen():
    for name in ("vorlage.wav", "vorlage.txt"):
        (ordner() / name).unlink(missing_ok=True)
    stoppen()


def status(zeitlimit=0.6):
    """Zustand des Servers (dict) oder None, wenn er nicht laeuft."""
    try:
        with urllib.request.urlopen(ADRESSE + "/status", timeout=zeitlimit) as r:
            return json.loads(r.read() or b"{}")
    except (urllib.error.URLError, OSError, ValueError):
        return None


def bereit():
    s = status()
    return bool(s and s.get("bereit"))


def laeuft_prozess():
    p = _PROZESS["p"]
    return p is not None and p.poll() is None


def starten():
    """Startet den Sprachserver unsichtbar (wenn eingerichtet und nicht schon aktiv). True = laeuft/startet."""
    if status() is not None or laeuft_prozess():
        return True
    if sys.platform not in ("win32", "darwin") or not eingerichtet():
        return False
    o = ordner()
    ziel = o / "qwen_server.py"
    try:
        shutil.copyfile(server_quelle(), ziel)        # immer die Fassung, die zu dieser Jarvis-Version gehoert
    except OSError:
        if not ziel.exists():
            return False
    umgebung = dict(os.environ, HF_HOME=str(o / "hf"), PYTHONIOENCODING="utf-8")
    umgebung.pop("PYTHONPATH", None)
    umgebung.pop("PYTHONHOME", None)
    extra = {"start_new_session": True} if IST_MAC else {"creationflags": KEIN_FENSTER}
    try:
        _PROZESS["p"] = subprocess.Popen(
            [str(python_pfad()), str(ziel), "--ordner", str(o), "--port", str(PORT), "--entwerfen",
             "--eltern", str(os.getpid())],
            cwd=str(o), env=umgebung, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)
    except OSError:
        return False
    return True


def im_hintergrund_starten():
    threading.Thread(target=starten, daemon=True).start()


def stoppen():
    p = _PROZESS["p"]
    if p is not None and p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()
    _PROZESS["p"] = None


def teil(text, zeitlimit=120):
    """Ein Satzteil -> (wav-Pfad, []) wie stimme.edge_teil. Fehler -> Exception."""
    daten = json.dumps({"text": text}).encode("utf-8")
    anfrage = urllib.request.Request(ADRESSE + "/speak", data=daten, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(anfrage, timeout=zeitlimit) as r:
        wav = r.read()
    if len(wav) < 100:
        raise RuntimeError("Lokale Stimme lieferte keinen Ton.")
    pfad = os.path.join(tempfile.gettempdir(), f"jarvis_qwen_{time.time_ns()}_{threading.get_ident()}.wav")
    with open(pfad, "wb") as f:
        f.write(wav)
    return pfad, []


def zustand_text():
    """Kurzbeschreibung fuer die Einstellungen."""
    if sys.platform not in ("win32", "darwin"):
        return "Nur auf dem Mac mit Apple-Chip oder unter Windows mit NVIDIA-Grafikkarte."
    if not eingerichtet():
        return "Noch nicht eingerichtet."
    s = status()
    if s is None:
        return "Eingerichtet, Sprachserver laeuft nicht (startet, sobald die Stimme gewaehlt ist)."
    if s.get("bereit"):
        dauer = f", letzter Satz in {s.get('sekunden')} s" if s.get("saetze") else ""
        return f"Bereit auf {s.get('geraet') or '?'}{dauer}."
    if s.get("phase") == "fehler":
        return f"Fehler: {s.get('fehler', '')}"
    return f"Sprachserver {s.get('phase', 'startet')} ... (der erste Start dauert etwas)"
