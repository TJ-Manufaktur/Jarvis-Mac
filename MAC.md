# Jarvis für macOS – Umbauplan

Dieses Projekt (`TJ-Manufaktur/Jarvis-Mac`) ist eine Kopie von `TJ-Manufaktur/Jarvis` (Windows) mit der vollständigen
Versionsgeschichte. Hier entsteht die Mac-Version. Windows und Mac werden **getrennt** weiterentwickelt (siehe Spielregeln).

## Spielregeln

- **Windows-Verhalten nicht verändern.** Jede Mac-Anpassung wird hinter `sys.platform == "darwin"` bzw. in eigenen
  Mac-Modulen gebaut. Was unter Windows läuft, muss unverändert weiterlaufen (Selbsttest muss unter Windows bestehen).
- **Mac-Teile bündeln statt verstreuen.** Alles Mac-Spezifische steht in `mac.py`. Im übrigen Code gibt es nur einen
  kurzen Abzweig am Anfang der jeweiligen Funktion (`if sys.platform == "darwin": return mac.…`), der Windows-Weg darunter
  bleibt unverändert. So gibt es beim Zusammenführen kaum Konflikte – besonders in `assistent.py` (rund 9.000 Zeilen).
- **Windows und Mac werden getrennt weiterentwickelt** (Entscheidung des Projektinhabers, Dezember 2026).
  Kein `git merge upstream/main` und keine Übernahme aus `TJ-Manufaktur/Jarvis`, solange der Projektinhaber es nicht
  ausdrücklich verlangt. Was nur für Windows beauftragt wird, kommt nicht hierher; was nur für den Mac beauftragt wird,
  nicht ins Windows-Projekt. Nur bei „auf beiden“ wird es in beide Projekte eingebaut (jeweils passend).
- **Nichts an Jarvis-Updates schicken.** Die Mac-Releases landen nur in diesem Projekt (`v<Version>-mac`). Der
  Windows-Ablauf `release.yml` startet hier nur von Hand und soll nicht benutzt werden.
- Alle Regeln aus `CLAUDE.md` gelten weiter (Sicherheit, keine Geheimnisse an die KI, Persönliches nie ins Repo).

## Was schon plattformunabhängig ist

KI-Anbindung, Gedächtnis, Persönlichkeit, Timer/Wecker, Listen, Kalender, Wetter, Nachrichten, Radio/Podcasts
(miniaudio + PyAudio), Spotify (Web API), Home Assistant, Spracherkennung (sherpa-onnx), Stimmprofile, Boxen, Twitch,
Kochmodus, Ablage, Teilen, Sichern, Datenschutz, schnelle Antworten. Oberfläche: customtkinter läuft auf macOS.

## Was umgebaut werden muss

| Bereich | Windows heute | Mac-Ersatz | Aufwand |
|---|---|---|---|
| Speicherort | `%LOCALAPPDATA%\Jarvis` (`assistent.py` `daten_ordner`, `updater.py`, `skills.py`, `lively.py`) | `~/Library/Application Support/Jarvis` | leicht |
| Programme/Dateien öffnen | `os.startfile`, PowerShell, `PROGRAMM_ALIASE` | `open` / `open -a App` | leicht |
| Töne, Ersatzstimme | `winsound`, `winmm`/MCI (`mp3_abspielen`), `pyttsx3` (SAPI) | PyAudio-Weg (`audiogeraete`) überall, Ersatzstimme `say` | leicht |
| Stimme | edge-tts (geht auch auf Mac) | **zusätzlich macOS-Stimmen** (`say -v … -o datei.aiff` bzw. AVSpeechSynthesizer), Premium/Enhanced-Stimmen | mittel |
| Lautstärke/Ducking | `pycaw` + `comtypes` | `osascript -e "set volume …"` | leicht |
| Systemstatus, Sperren, Ruhezustand | `ctypes.windll`, PowerShell (`alltag.py`) | `psutil`, `pmset`, `osascript` | leicht–mittel |
| Tray-Symbol, Autostart | `pystray` (Win32), Autostart-Verknüpfung | Menüleiste (`pystray`/`rumps`), LaunchAgent `~/Library/LaunchAgents` | mittel |
| Passwörter/Tokens | DPAPI (`kalender.schuetzen/entschuetzen`, `pakete.py`) | macOS-Schlüsselbund (Paket `keyring`) | mittel |
| Wächter/Selbstheilung | `waechter.py` (Prozesse per Win32) | gleicher Ansatz mit `psutil`/LaunchAgent `KeepAlive` | mittel |
| PC bedienen | `bedienen.py`: SendInput, UI Automation, Fenster per Win32, PowerShell | Bedienungshilfen-API (pyobjc/AppleScript), `pyautogui`; Nutzer muss „Bedienungshilfen“ und „Bildschirmaufnahme“ erlauben | **schwer** |
| HUD-Wallpaper | Lively / Wallpaper Engine (`lively.py`) | Fenster auf Schreibtisch-Ebene (pyobjc, `NSWindow` Level Desktop) oder Plash | **schwer** |
| Media Player für AAC-Radio | WMPlayer.OCX per PowerShell | miniaudio kann kein AAC → `afplay`/AVPlayer | mittel |
| Updates | `updater.py` + ZIP + PowerShell-Skript, Inno-Setup | `.app` in `.dmg`, Update ersetzt die `.app` | mittel |
| Bau & Verteilung | PyInstaller `.exe`, `installer/` | PyInstaller/py2app `.app`, `.dmg`, **Signieren + Notarisieren** (Apple Developer Program, 99 $/Jahr), sonst blockiert Gatekeeper und Rechte-Abfragen kommen nach jedem Update neu | mittel, Kosten |
| Rechte | – | Mikrofon, Bedienungshilfen, Bildschirmaufnahme, ggf. Automation: Abfrage in der Ersteinrichtung erklären | mittel |

## Stand (Teil 1 erledigt)

Erledigt in `mac.py` und den Abzweigen: Speicherort `~/Library/Application Support/Jarvis`, Programme starten/suchen
(`.app` in den Programme-Ordnern, `open -a`), Dateien/Webseiten öffnen, Lautstärke (osascript), Sperren/Ruhezustand/
Herunterfahren (pmset/System Events, mit „Abbrechen“), Terminal-Befehle (zsh, Sperrliste), Papierkorb (Finder, sonst
`~/.Trash`), Töne und Ersatzstimme (afplay/say), **macOS-Stimmen** in der Stimmauswahl (`mac:<Name>`, `say` als WAV durch
denselben Sprachstrom, auch für die Boxen), Passwörter im **Schlüsselbund** (`keyring`, statt DPAPI), Skills nach
Application Support, kein Zugangscode/kein GitHub-Token, Fenster schließen = ins Dock, Cmd+Q beendet sauber.
Lokale KI: `lokale_ki.py` (Ollama, Modellauswahl Qwen 3.5/3.6 und Gemma 4 nach Arbeitsspeicher, Download ueber
`/api/pull`, `reasoning_effort: none` fuer schnelle Antworten, Einstellung `lokal_nachdenken`), Test `lokale_ki_test.py`.
Der KI werden die Windows-only-Werkzeuge (`mac.NUR_WINDOWS_WERKZEUGE`) nicht angeboten.
Bau: `.github/workflows/mac.yml` → `Jarvis.app` + `Jarvis.dmg` (ad-hoc signiert, Apple-Chip, macOS 13+), Selbsttest
der fertigen App, Release `v<Version>-mac` in diesem Projekt. Installation für Nutzer: `MAC-INSTALLATION.md`.

Teil 2: `mac_helfer.py` – eigener Prozess (`--mac-helfer`, pyobjc) mit **Menüleisten-Symbol** und **Live-Wallpaper**
(randloses WKWebView-Fenster je Monitor auf `kCGDesktopWindowLevel`, lädt `http://127.0.0.1:<port>/hud`). Befehle aus der
Menüleiste gehen über `/aktion?was=…&schluessel=…` (Schlüssel per Umgebungsvariable, `helfer_aktion_pruefen`).
Einstellung `wallpaper_modus = "mac"`. **Updates:** `mac_update.py` – Baunummer in `mac_build.txt` (aus dem Bau),
Quelle ist das öffentliche Projekt `TJ-Manufaktur/Jarvis-Mac-Updates` (nur .dmg, Release `mac-<Baunummer>`, vom Bau
mit Secret `MAC_UPDATES_TOKEN` angelegt; Einstellung `mac_update_quelle`), Laden mit SHA-256, Update-Skript ersetzt
die App und startet neu. Test `mac_update_test.py`.

Offen: Fenster/Maus/Tastatur/Bedienelemente (Bedienungshilfen-API), AAC-Radio (AVPlayer), Autostart-Schalter
(LaunchAgent), Intel-Macs.

## Reihenfolge

1. **Plattform-Schicht** anlegen und die leichten Punkte umziehen (Speicherort, Öffnen, Töne, Lautstärke, Systemstatus).
2. Jarvis startet auf dem Mac: Oberfläche, Mikrofon, Aktivierungswort, Spracherkennung, Antworten, Stimme (edge-tts).
3. Schlüsselbund, Menüleiste, Autostart, Wächter, **macOS-Stimmen** als Auswahl.
4. PC bedienen (macOS), HUD auf dem Schreibtisch.
5. Bau als `.app`/`.dmg`, Signieren/Notarisieren, Updates – danach Zusammenführen mit dem Windows-Projekt.

## Testen

- Ablauf `Mac` (GitHub Actions, `macos-latest`) führt bei jedem Push `mac_test.py`, die Tests ohne Internet und den
  Selbsttest aus und baut die App. Neue Mac-Teile bekommen Tests in `mac_test.py`.
- Mikrofon, Rechte-Abfragen, Stimme und Bedienung müssen auf einem echten Mac geprüft werden.
- `selbsttest()` (in `assistent.py`) soll am Ende auch auf dem Mac „BESTANDEN“ ergeben; Windows-only-Prüfungen
  dort per `sys.platform` überspringen.
