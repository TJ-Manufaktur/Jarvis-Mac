# Jarvis auf dem Mac installieren

Jarvis ist ein persönlicher Sprachassistent. Diese Anleitung führt Schritt für Schritt durch die Installation auf einem Mac.

## Was du brauchst

- Einen Mac mit **Apple-Chip** (M1, M2, M3, M4 …). Macs mit Intel-Prozessor werden nicht unterstützt.
  Prüfen: Apfel-Menü  → **Über diesen Mac** → bei „Chip“ steht „Apple M…“.
- **macOS 13 (Ventura) oder neuer**.
- Ein Mikrofon (eingebaut reicht) und Internet für die Ersteinrichtung.
- Die Datei **Jarvis.dmg** (bekommst du von der Person, die dir Jarvis gibt).

Jarvis ist kostenlos und braucht **keinen Zugangscode**.

## 1. Installieren

1. **Jarvis.dmg** doppelt anklicken. Es öffnet sich ein Fenster mit **Jarvis** und dem Ordner **Programme**.
2. **Jarvis** mit der Maus auf **Programme** ziehen. Fertig kopiert.
3. Das Fenster schließen und in der Seitenleiste des Finders bei „Jarvis“ auf das Auswerfen-Symbol ⏏ klicken.

## 2. Das erste Öffnen (wichtig)

Jarvis ist ein privates Projekt und nicht bei Apple registriert. Deshalb fragt macOS beim ersten Start nach.
Das ist normal und nur **einmal** nötig.

**macOS 15 (Sequoia) und neuer:**
1. Im Ordner **Programme** doppelt auf **Jarvis** klicken. Es erscheint: „Jarvis“ kann nicht geöffnet werden / Apple konnte
   nicht überprüfen … → auf **Fertig** klicken (nicht „In den Papierkorb legen“).
2. Apfel-Menü  → **Systemeinstellungen** → **Datenschutz & Sicherheit** → ganz nach unten scrollen.
3. Bei „Jarvis wurde blockiert …“ auf **Dennoch öffnen** klicken und mit Passwort oder Touch ID bestätigen.
4. Im nächsten Fenster noch einmal **Öffnen** klicken.

**macOS 13 und 14:**
1. Im Ordner **Programme** mit gedrückter **ctrl-Taste** auf **Jarvis** klicken (oder Rechtsklick) → **Öffnen**.
2. In der Meldung noch einmal **Öffnen** klicken.

**Falls die Meldung „Jarvis ist beschädigt und kann nicht geöffnet werden“ kommt:**
Das passiert manchmal, wenn die Datei über bestimmte Messenger oder Cloud-Dienste kam. Dann:
1. **Terminal** öffnen (Programme → Dienstprogramme → Terminal).
2. Diese Zeile hineinkopieren und Enter drücken:
   ```
   xattr -dr com.apple.quarantine /Applications/Jarvis.app
   ```
3. Jarvis normal öffnen.

## 3. Berechtigungen erlauben

Beim ersten Benutzen fragt macOS nach diesen Rechten – bitte jeweils **Erlauben** bzw. **OK** klicken:

| Abfrage | Wofür |
|---|---|
| „Jarvis“ möchte auf das **Mikrofon** zugreifen | damit Jarvis „Hey Jarvis“ hört und versteht, was du sagst |
| „Jarvis“ möchte **System Events** / den **Finder** steuern | Lautstärke ändern, Dateien in den Papierkorb legen, Mac sperren |
| „Jarvis“ möchte auf den **Schlüsselbund** zugreifen → **Immer erlauben** | Passwörter (Kalender, Postfach) sicher speichern |

Optional, nur wenn Jarvis auf den Bildschirm schauen soll („Was siehst du auf meinem Bildschirm?“):
Systemeinstellungen → **Datenschutz & Sicherheit** → **Bildschirm- & Systemaudioaufnahme** → **Jarvis** einschalten.

Hast du aus Versehen „Nicht erlauben“ geklickt: Systemeinstellungen → **Datenschutz & Sicherheit** → **Mikrofon**
(bzw. **Automation**) → Jarvis einschalten und Jarvis neu starten.

## 4. Ersteinrichtung

Beim ersten Start führt dich Jarvis durch ein paar Seiten:

1. **KI auswählen:** Am einfachsten und kostenlos ist **Google Gemini**. Dafür auf aistudio.google.com mit einem
   Google-Konto anmelden, „Get API key“ → Schlüssel erstellen und in Jarvis einfügen.
2. **Mikrofon und Lautsprecher** wählen (meist „Standard“ lassen).
3. **Spracherkennung:** „Google“ (kein Download) oder „lokal“ (nichts verlässt den Mac – auf Apple-Chips sehr schnell,
   empfohlen: „lokal genau“).
4. **Wohnort** für Wetter und Feiertage.

Danach einfach **„Hey Jarvis“** sagen.

## 5. Tipps für den Mac

- **Mac-Stimme:** Einstellungen → **Sprache** → **Stimme**. Neben den Online-Stimmen (Florian, Brian …) stehen dort alle
  deutschen **macOS-Stimmen** – sie laufen ohne Internet. Schönere Stimmen (Premium/Erweitert) laden:
  Systemeinstellungen → **Bedienungshilfen** → **Gesprochene Inhalte** → bei **Systemstimme** auf das Info-Symbol (i) bzw.
  **Stimmen verwalten** → **Deutsch** → z. B. „Anna (Premium)“ laden. Danach Jarvis neu starten.
- **Siri-Stimme:** Siri-Stimmen gibt macOS nicht einzeln an andere Programme heraus, darum fehlen sie in der Liste. So geht
  es trotzdem: Systemeinstellungen → **Bedienungshilfen** → **Gesprochene Inhalte** → **Systemstimme** auf z. B.
  „Siri-Stimme 2“ stellen und in Jarvis die Stimme **„Systemstimme von macOS“** wählen.
- **Coding-Modell:** Einstellungen → **KI** → **„Coding-Modell“**: Haken setzen, „Lokal mit Ollama“ und
  `qwen3-coder:30b` wählen (19 GB, ab 32 GB Arbeitsspeicher), **Laden** drücken, speichern. Fragen rund ums
  Programmieren beantwortet dann dieses Modell, alles andere das normale. Auch Skills baut Jarvis damit.
- **Kern-Umbau (eigener Quellcode):** Einstellungen → **System** → **„Jarvis darf seinen eigenen Quellcode ändern“**
  anhaken und mit **„Quellcode einlesen (ZIP)“** die Quellcode-ZIP genau zu deinem Bau wählen – Jarvis lädt seinen
  Quellcode nie selbst herunter, ohne Quellcode gibt es nur Skills. Danach z. B. „Bau dich so um, dass …“. Jarvis legt
  ein Backup an, baut sich um, testet sich, startet neu und prüft sich danach (Diagnose); klappt das nicht, stellt er
  den letzten funktionierenden Stand wieder her. Nach einem Update muss der Quellcode des neuen Baus eingelesen werden.
- **Volle Freigabe:** Einstellungen → **System** → **„Volle Freigabe“** anhaken und `VOLLE FREIGABE` eintippen. Kann
  Jarvis einen Teil einer Aufgabe nicht, lernt er es dann selbst (Skill, notfalls Kern-Umbau), schaltet es ohne Rückfrage
  ein und macht die Aufgabe weiter – höchstens 3-mal pro Aufgabe, nur für dein Profil. Jarvis kann diese Einstellung nie
  selbst ein- oder ausschalten. Sicherheitsabfragen, Backups und Diagnose bleiben.
- **Leerlauf-Ausbau** (darunter): Nach 20 Minuten ohne Eingabe sucht Jarvis sich selbst eine Verbesserung und baut sie
  ein (höchstens stündlich, ohne Ansage, mit Verlauf). Nur mit lokaler KI (Ollama) – oder mit Tageslimit, dann auch mit
  Claude oder ChatGPT. Nach dem Eintragen **„Leerlauf übernehmen“** drücken.
- **Lokale KI nur unzensiert:** Unter Einstellungen → KI → „Lokale KI“ bietet Jarvis nur unzensierte Modelle an
  (abliterated von huihui_ai, dazu Qwen 3.8 27B Uncensored von AtomicChat) – 15 Stück von 2 GB bis 81 GB, alle auswählbar. Für ein MacBook mit 64 GB passen am besten
  „Qwen 3.6 27B“, „Qwen 3.6 35B MoE“ oder „Qwen 4 35B MoE“.
- **Gedächtnis aus anderen KIs:** Gedächtnis-Fenster → **„Aus anderer KI importieren“**. Export-Prompt kopieren, in
  ChatGPT, Claude oder Gemini einfügen, Antwort zurück in Jarvis einfügen (oder Export-Datei laden), Vorschau prüfen,
  übernehmen. **„Für lokale KI ausgeben“** schreibt ein Ollama-Modelfile, damit auch Ollama außerhalb von Jarvis es kennt.
- **Skills vorladen:** Eingeschaltete Skills startet Jarvis beim Start selbst. Bei älteren Skills wählst du im
  Skills-Menü unter „Beim Start ausführen“, was dabei gestartet wird.
- **Jarvis-Stimme lokal (Beta, Apple-Chip):** eine eigene, selbst entworfene Jarvis-Stimme (Qwen3-TTS über MLX), die
  komplett auf dem Mac berechnet wird. Einstellungen → **Sprache** → **„Jarvis-Stimme lokal (Beta)“** → **Einrichten**:
  Ein Terminal-Fenster lädt einmalig ca. 8 bis 10 GB (Python, mlx-audio, Modelle). Wer schon eine selbst entworfene
  Vorlage hat (z. B. `jarvis_ref.wav`), wählt vorher **„Vorlage übernehmen …“** und trägt den Satz daraus ein – ohne
  Vorlage entwirft Jarvis die Stimme beim ersten Start selbst. Danach oben bei Stimme **„Jarvis lokal“** wählen. Bis das
  Modell geladen ist, spricht Florian. Ein selbst gestarteter Sprachserver auf Port 8008 (z. B. aus dem Ordner
  `lokales-tts`) sollte vorher beendet werden.
- **Lokale KI ohne Internet (Qwen, Gemma):** Statt Gemini kann Jarvis eine KI direkt auf dem Mac nutzen – deine Fragen
  verlassen ihn dann nicht. Dafür einmal das kostenlose Programm **Ollama** von ollama.com/download installieren und
  öffnen. Dann in Jarvis: Einstellungen → **KI** → **Lokale KI (Qwen, Gemma)** → Modell wählen → **Laden und verwenden**
  → **Speichern**. Jarvis schlägt das passende Modell für deinen Arbeitsspeicher vor:

  | Arbeitsspeicher des Macs | passendes Modell | Download |
  |---|---|---|
  | 8 GB | Qwen 3.5 klein oder Gemma 4 klein | ca. 4–7 GB |
  | 16 GB | Gemma 4 mittel oder Qwen 3.5 mittel | ca. 8–10 GB |
  | 24 GB | Gemma 4 groß | ca. 8 GB |
  | 32 GB | Gemma 4 26B MoE oder Qwen 3.6 sehr groß | ca. 19 GB |
  | 48 GB | Qwen 3.6 35B MoE (stark beim Programmieren, trotzdem schnell) | ca. 23 GB |
  | 64 GB und mehr | Qwen 4 35B MoE (neuestes Qwen, Ollama 0.40.21 oder neuer) | ca. 37 GB |

  Lokale Modelle antworten langsamer und sind etwas weniger schlau als Gemini – dafür kostenlos und privat.
- **Mit dem Mac starten:** Systemeinstellungen → **Allgemein** → **Anmeldeobjekte** → bei „Beim Anmelden öffnen“ auf
  **+** → **Jarvis** wählen.
- **Symbol in der Menüleiste:** Oben rechts neben der Uhr erscheint das Jarvis-Symbol. Darüber: Fenster anzeigen,
  Sprechen stoppen, Einstellungen, Fehlerbericht und Beenden.
- Jarvis liegt nach dem Schließen des Fensters im **Dock** und hört weiter zu. Ganz beenden: Menüleisten-Symbol →
  **Jarvis beenden**, im Dock Rechtsklick → **Beenden** oder ⌘Q.
- **Live-Wallpaper:** Einstellungen → **Desktop** → „**Jarvis-HUD als Schreibtisch-Hintergrund**“ → **Speichern**. Das
  animierte HUD liegt dann hinter den Schreibtisch-Symbolen, auf Wunsch auf allen Monitoren. Ausschalten: dort „Aus“.

## Was auf dem Mac (noch) nicht geht

- Fenster anordnen, Maus und Tastatur fremder Programme bedienen (Programme starten, Dateien, Papierkorb und
  Terminal-Befehle gehen).
- Einige Radiosender im AAC-Format – Jarvis sagt dann Bescheid, einfach einen anderen Sender nehmen.

## Updates

Jarvis sucht beim Start selbst nach einer neuen Version (abschaltbar unter Einstellungen → **System**). Ist eine da,
fragt er nach, lädt sie, prüft die Prüfsumme, ersetzt die App und startet neu. Von Hand: „**Jarvis, gibt es ein
Update?**“ oder Einstellungen → System → **Jetzt nach Updates suchen**.
**Einstellungen, Gedächtnis, Listen und Profile bleiben erhalten.** Nach einem Update fragt macOS eventuell noch einmal
nach dem Mikrofon und dem Schlüsselbund – wieder **Erlauben** bzw. **Immer erlauben** klicken.

Klappt das automatische Update nicht (z. B. weil Jarvis nicht im Ordner Programme liegt oder dein Benutzer dort keine
Schreibrechte hat): neue **Jarvis.dmg** wie bei Schritt 1 installieren und „Ersetzen“ wählen.

## Deinstallieren

1. Jarvis beenden und **Programme → Jarvis** in den Papierkorb legen.
2. Wer auch alle Daten löschen will: im Finder **Gehe zu → Gehe zu Ordner …** (⇧⌘G) und nacheinander öffnen und löschen:
   - `~/Library/Application Support/Jarvis` (Einstellungen der Profile, Listen, Modelle)
   - `~/.ki_assistent.json` und `~/.ki_assistent_gedaechtnis.json` (Einstellungen und Gedächtnis)

   Gespeicherte Passwörter: Programm **Schlüsselbundverwaltung** → nach „Jarvis“ suchen → löschen.

## Hilfe

Etwas klappt nicht? Sag **„Melde ein Problem“** – Jarvis legt eine ZIP-Datei ohne Passwörter und persönliche Daten auf
den Schreibtisch. Die kannst du der Person schicken, von der du Jarvis hast.
