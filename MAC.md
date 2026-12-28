# Jarvis für macOS – Umbauplan

Dieses Projekt (`TJ-Manufaktur/Jarvis-Mac`) ist eine Kopie von `TJ-Manufaktur/Jarvis` (Windows) mit der vollständigen
Versionsgeschichte. Hier entsteht die Mac-Version. Ziel ist, die Mac-Teile später wieder ins Hauptprojekt zurückzuführen,
damit es **ein** Jarvis für Windows und Mac gibt (zwei Downloads aus einem Release: `Jarvis-Setup.exe` und `Jarvis.dmg`).

## Spielregeln

- **Windows-Verhalten nicht verändern.** Jede Mac-Anpassung wird hinter `sys.platform == "darwin"` bzw. in eigenen
  Mac-Modulen gebaut. Was unter Windows läuft, muss unverändert weiterlaufen (Selbsttest muss unter Windows bestehen).
- **Plattform-Teile bündeln statt verstreuen.** Neue Mac-Funktionen in ein Paket `plattform/` legen
  (`plattform/__init__.py` wählt, `plattform/windows.py`, `plattform/mac.py`). Der restliche Code ruft nur noch diese
  Schicht auf. So gibt es beim Zusammenführen kaum Konflikte – besonders in `assistent.py` (rund 9.000 Zeilen).
- **Neue Funktionen aus dem Windows-Projekt regelmäßig übernehmen** (dort wird parallel weiterentwickelt):
  ```
  git fetch upstream
  git merge upstream/main
  ```
  (`upstream` = `https://github.com/TJ-Manufaktur/Jarvis`; einmalig: `git remote add upstream <Adresse>`)
- **Nichts veröffentlichen.** Hier gibt es keinen Release-Bau und keine Zugangscodes. Der Windows-Ablauf
  `release.yml` startet nur von Hand und soll hier nicht benutzt werden.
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

## Reihenfolge

1. **Plattform-Schicht** anlegen und die leichten Punkte umziehen (Speicherort, Öffnen, Töne, Lautstärke, Systemstatus).
2. Jarvis startet auf dem Mac: Oberfläche, Mikrofon, Aktivierungswort, Spracherkennung, Antworten, Stimme (edge-tts).
3. Schlüsselbund, Menüleiste, Autostart, Wächter, **macOS-Stimmen** als Auswahl.
4. PC bedienen (macOS), HUD auf dem Schreibtisch.
5. Bau als `.app`/`.dmg`, Signieren/Notarisieren, Updates – danach Zusammenführen mit dem Windows-Projekt.

## Testen

- `Mac-Test` (GitHub Actions, `macos-latest`) führt bei jedem Push die Tests ohne Internet aus
  (`alltag_test`, `medien_test`, `boxen_test`, `extras_test`, `stimme_test`). Neue Mac-Teile bekommen eigene Tests dort.
- Mikrofon, Rechte-Abfragen, Stimme und Bedienung müssen auf einem echten Mac geprüft werden.
- `selbsttest()` (in `assistent.py`) soll am Ende auch auf dem Mac „BESTANDEN“ ergeben; Windows-only-Prüfungen
  dort per `sys.platform` überspringen.
