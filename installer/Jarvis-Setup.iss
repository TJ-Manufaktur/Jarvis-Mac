; Jarvis – Web-Installer
; Lädt die jeweils neueste Programmversion aus den GitHub-Releases herunter,
; prüft die SHA-256-Prüfsumme und installiert sie. Wird auch von Jarvis selbst für Updates genutzt.
; Mit /DMitCode (privates Update-Projekt): fragt bei der Erstinstallation nach dem Zugangscode und lädt
; über zugang.ps1 mit diesem Code. Der Code wird in %LOCALAPPDATA%\Jarvis\zugangscode.txt gespeichert,
; damit Updates ohne Nachfrage laufen. Still installieren mit Code: /CODE=github_pat_...

#define AppName "Jarvis"
#define AppPublisher "TJ Manufaktur"
#define AppExe "Jarvis.exe"
#ifndef Repo
  #define Repo "TJ-Manufaktur/Jarvis"
#endif
#define ZipName "Jarvis-app.zip"
#ifndef SetupVersion
  #define SetupVersion "1.0.0"
#endif

[Setup]
AppId={{7C9A9E70-03B4-44DC-8BDF-96329E62A08D}
AppName={#AppName}
AppVersion={#SetupVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=https://tj-manufaktur.de
AppSupportURL=https://github.com/{#Repo}
AppUpdatesURL=https://github.com/{#Repo}/releases
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
OutputBaseFilename=Jarvis-Setup
OutputDir=..\dist-installer
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
; HUD-Stil: dunkles Fenster (Inno Setup ab 6.6), eigene Bilder (tools/installer_bilder.py)
#if Ver >= EncodeVer(6,6,0)
WizardStyle=modern dark
#else
WizardStyle=modern
#endif
WizardImageFile=wizard_gross_100.bmp,wizard_gross_200.bmp
WizardSmallImageFile=wizard_klein_100.bmp,wizard_klein_200.bmp
CloseApplications=force
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UsePreviousAppDir=yes
UsePreviousTasks=yes

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Messages]
WelcomeLabel1=Willkommen bei {#AppName}
WelcomeLabel2=In wenigen Schritten ist {#AppName} auf diesem PC eingerichtet. Die neueste Version wird dabei direkt heruntergeladen.%n%nAlles lässt sich später in den Einstellungen ändern.
FinishedHeadingLabel={#AppName} ist bereit
FinishedLabel={#AppName} wurde installiert und kann jetzt gestartet werden.

[Tasks]
Name: "desktopicon"; Description: "Verknüpfung auf dem Desktop anlegen"; GroupDescription: "Zusätzliche Verknüpfungen:"
Name: "autostart"; Description: "Jarvis beim Anmelden an Windows automatisch starten"; GroupDescription: "Zusätzliche Verknüpfungen:"; Flags: unchecked

[Dirs]
Name: "{app}"

#ifdef MitCode
[Files]
Source: "zugang.ps1"; Flags: dontcopy
#endif

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{#AppName} HUD-Wallpaper-Ordner"; Filename: "{app}\_internal\wallpaper"
Name: "{group}\{#AppName} deinstallieren"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "{#AppName} jetzt starten"; Flags: nowait postinstall

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /IM {#AppExe} /F"; Flags: runhidden; RunOnceId: "JarvisBeenden"

[UninstallDelete]
; Programmdateien wurden heruntergeladen (nicht von Inno kopiert) -> beim Deinstallieren entfernen.
; Einstellungen und Gedächtnis (im Benutzerordner) bleiben erhalten.
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\{#AppExe}"

[Code]
var
  DownloadPage: TDownloadWizardPage;

function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  Result := True;
end;

function ExpectedHash(const ShaFile: String): String;
var
  Lines: TArrayOfString;
  S: String;
  P: Integer;
begin
  Result := '';
  if LoadStringsFromFile(ShaFile, Lines) and (GetArrayLength(Lines) > 0) then
  begin
    S := Trim(Lines[0]);
    P := Pos(' ', S);
    if P > 0 then
      S := Copy(S, 1, P - 1);
    Result := Lowercase(S);
  end;
end;

function PruefsummeOk: Boolean;
var
  Expected, Actual: String;
begin
  Expected := ExpectedHash(ExpandConstant('{tmp}\{#ZipName}.sha256'));
  Actual := Lowercase(GetSHA256OfFile(ExpandConstant('{tmp}\{#ZipName}')));
  Result := (Expected <> '') and (Expected = Actual);
  if not Result then
    SuppressibleMsgBox('Die heruntergeladene Datei ist beschädigt (Prüfsumme stimmt nicht). ' +
      'Bitte später erneut versuchen.', mbCriticalError, MB_OK, IDOK);
end;

#ifdef MitCode
var
  CodePage: TInputQueryWizardPage;
  CodeBekannt: Boolean;

function CodeDatei: String;
begin
  Result := ExpandConstant('{localappdata}\Jarvis\zugangscode.txt');
end;

{ Ruft zugang.ps1 auf. Gibt den Exitcode zurück (0 = ok) und bei Fehlern die Meldung. }
function Zugang(const Aktion: String; var Meldung: String): Integer;
var
  Code: Integer;
  Text: AnsiString;
begin
  DeleteFile(ExpandConstant('{tmp}\fehler.txt'));
  if not Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{tmp}\zugang.ps1') +
              '" -Aktion ' + Aktion + ' -CodeDatei "' + ExpandConstant('{tmp}\code.txt') + '" -Ziel "' +
              ExpandConstant('{tmp}') + '" -Repo "{#Repo}"', '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Code := 3;
  Result := Code;
  Meldung := '';
  if (Code <> 0) and LoadStringFromFile(ExpandConstant('{tmp}\fehler.txt'), Text) then
    Meldung := Trim(String(Text));
  if (Code <> 0) and (Meldung = '') then
    Meldung := 'Unbekannter Fehler (' + IntToStr(Code) + ').';
end;

procedure CodeVorbereiten;
var
  Param: String;
  Gespeichert: AnsiString;
begin
  ExtractTemporaryFile('zugang.ps1');
  Param := Trim(ExpandConstant('{param:CODE|}'));
  if Param <> '' then
    CodeBekannt := SaveStringToFile(ExpandConstant('{tmp}\code.txt'), Param, False)
  else if FileExists(CodeDatei) then
    CodeBekannt := FileCopy(CodeDatei, ExpandConstant('{tmp}\code.txt'), False)
  else
    CodeBekannt := False;
  CodePage := CreateInputQueryPage(wpWelcome, 'Zugangscode',
    'Jarvis gibt es nur auf Einladung.',
    'Bitte gib den Zugangscode ein, den du bekommen hast. Du brauchst ihn nur einmal – ' +
    'Updates kommen danach automatisch.');
  CodePage.Add('Zugangscode:', True);
  { Bereits gespeicherten Code vorausfuellen (verdeckt) - so sieht man die Seite, muss aber nichts tippen }
  if CodeBekannt and LoadStringFromFile(ExpandConstant('{tmp}\code.txt'), Gespeichert) then
    CodePage.Values[0] := Trim(String(Gespeichert));
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  { Nur stille Installationen (Updates aus Jarvis) ueberspringen die Code-Seite }
  Result := (PageID = CodePage.ID) and CodeBekannt and WizardSilent;
end;
#endif

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage('Jarvis wird heruntergeladen',
    'Die neueste Version wird von GitHub geladen …', @OnDownloadProgress);
#ifdef MitCode
  CodeVorbereiten;
#endif
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Base: String;
#ifdef MitCode
  Meldung: String;
  Ergebnis: Integer;
#endif
begin
  Result := True;
#ifdef MitCode
  if CurPageID = CodePage.ID then
  begin
    if Trim(CodePage.Values[0]) = '' then
    begin
      SuppressibleMsgBox('Bitte den Zugangscode eingeben.', mbError, MB_OK, IDOK);
      Result := False;
      exit;
    end;
    SaveStringToFile(ExpandConstant('{tmp}\code.txt'), Trim(CodePage.Values[0]), False);
    WizardForm.NextButton.Enabled := False;
    try
      Ergebnis := Zugang('pruefen', Meldung);
    finally
      WizardForm.NextButton.Enabled := True;
    end;
    if Ergebnis <> 0 then
    begin
      SuppressibleMsgBox(Meldung, mbError, MB_OK, IDOK);
      Result := False;
    end;
    exit;
  end;
#endif
  if CurPageID = wpReady then
  begin
#ifdef MitCode
    DownloadPage.SetText('Jarvis wird heruntergeladen …', 'Die neueste Version wird geladen.');
    DownloadPage.ProgressBar.Style := npbstMarquee;
    DownloadPage.Show;
    try
      Ergebnis := Zugang('laden', Meldung);
    finally
      DownloadPage.Hide;
    end;
    if Ergebnis <> 0 then
    begin
      SuppressibleMsgBox('Download fehlgeschlagen:' + #13#10 + Meldung, mbCriticalError, MB_OK, IDOK);
      Result := False;
    end
    else
      Result := PruefsummeOk;
#else
    Base := 'https://github.com/{#Repo}/releases/latest/download/';
    DownloadPage.Clear;
    DownloadPage.Add(Base + '{#ZipName}', '{#ZipName}', '');
    DownloadPage.Add(Base + '{#ZipName}.sha256', '{#ZipName}.sha256', '');
    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
        Result := PruefsummeOk;
      except
        if DownloadPage.AbortedByUser then
          Log('Download abgebrochen.')
        else
          SuppressibleMsgBox('Download fehlgeschlagen:' + #13#10 + GetExceptionMessage + #13#10 + #13#10 + 'Bitte Internetverbindung prüfen.', mbCriticalError, MB_OK, IDOK);
        Result := False;
      end;
    finally
      DownloadPage.Hide;
    end;
#endif
  end;
end;

procedure ExtractApp;
var
  Zip, Dest: String;
  Code: Integer;
begin
  Zip := ExpandConstant('{tmp}\{#ZipName}');
  Dest := ExpandConstant('{app}');
  WizardForm.StatusLabel.Caption := 'Programmdateien werden entpackt …';
  ForceDirectories(Dest);
  { laufendes Jarvis beenden und alte Programmdateien entfernen }
  Exec(ExpandConstant('{cmd}'), '/C taskkill /IM {#AppExe} /F', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(800);
  DelTree(Dest + '\_internal', True, True, True);
  DeleteFile(Dest + '\{#AppExe}');
  if not Exec(ExpandConstant('{sys}\tar.exe'), '-xf "' + Zip + '" -C "' + Dest + '"', '',
              SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
  begin
    { Fallback für ältere Windows-Versionen }
    Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath ''' +
         Zip + ''' -DestinationPath ''' + Dest + ''' -Force"', '', SW_HIDE, ewWaitUntilTerminated, Code);
  end;
  if not FileExists(Dest + '\{#AppExe}') then
    RaiseException('Entpacken fehlgeschlagen – ' + Dest + '\{#AppExe} fehlt.');
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    ExtractApp;
#ifdef MitCode
    { Code merken, damit Jarvis und spätere Updates ohne Nachfrage laden können }
    ForceDirectories(ExpandConstant('{localappdata}\Jarvis'));
    FileCopy(ExpandConstant('{tmp}\code.txt'), CodeDatei, False);
#endif
  end;
end;
