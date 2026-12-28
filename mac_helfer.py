"""Mac-Helfer: ein eigener kleiner Prozess fuer das Symbol in der Menueleiste und das HUD als Live-Wallpaper.

Warum ein eigener Prozess? Menueleiste und Fenster auf Schreibtisch-Ebene brauchen auf dem Mac den Haupt-Thread - den hat
in Jarvis schon die Oberflaeche (tkinter). Der Helfer spricht mit Jarvis nur ueber die lokale HUD-Schnittstelle
(127.0.0.1) mit einem zufaelligen Schluessel, den nur Jarvis kennt. Er beendet sich, sobald Jarvis nicht mehr laeuft.

Start (macht Jarvis selbst): Jarvis --mac-helfer <port> <eltern-pid> <wallpaper 0|1> <alle-monitore 0|1>
Der Schluessel kommt ueber die Umgebungsvariable JARVIS_HELFER_SCHLUESSEL (nicht in der Prozessliste sichtbar).
"""

import os
import sys
import urllib.parse
import urllib.request

MENUE = [("Fenster anzeigen", "zeigen"), ("Stopp (Sprechen abbrechen)", "stopp"), (None, None),
         ("Fehlerbericht erstellen", "fehlerbericht"), ("Einstellungen", "einstellungen"), (None, None),
         ("Jarvis beenden", "beenden")]


def aktion_url(port, was, schluessel):
    return f"http://127.0.0.1:{int(port)}/aktion?" + urllib.parse.urlencode({"was": was, "schluessel": schluessel})


def senden(port, was, schluessel):
    try:
        with urllib.request.urlopen(aktion_url(port, was, schluessel), timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def eltern_lebt(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def starten(port, eltern_pid, wallpaper=True, alle_monitore=True, symbol_pfad=None):
    import AppKit
    import Foundation
    import objc
    import Quartz
    import WebKit

    schluessel = os.environ.get("JARVIS_HELFER_SCHLUESSEL", "")

    class Steuerung(AppKit.NSObject):
        def menue_(self, sender):
            senden(port, sender.representedObject(), schluessel)

        def pruefen_(self, timer):
            if not eltern_lebt(eltern_pid):
                AppKit.NSApp.terminate_(None)

        def bildschirme_(self, notiz):
            fenster_bauen()

    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)   # kein zweites Dock-Symbol
    steuerung = Steuerung.alloc().init()

    # ---- Menueleiste
    item = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(AppKit.NSVariableStatusItemLength)
    bild = AppKit.NSImage.alloc().initWithContentsOfFile_(symbol_pfad) if symbol_pfad else None
    if bild:
        bild.setSize_((18, 18))
        item.button().setImage_(bild)
    else:
        item.button().setTitle_("J")
    item.button().setToolTip_("Jarvis")
    menue = AppKit.NSMenu.alloc().init()
    for titel, was in MENUE:
        if titel is None:
            menue.addItem_(AppKit.NSMenuItem.separatorItem())
            continue
        eintrag = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(titel, "menue:", "")
        eintrag.setTarget_(steuerung)
        eintrag.setRepresentedObject_(was)
        menue.addItem_(eintrag)
    item.setMenu_(menue)

    # ---- Live-Wallpaper: ein randloses Fenster je Monitor auf Schreibtisch-Ebene (unter den Symbolen)
    fenster = []

    def fenster_bauen():
        for f in fenster:
            f.orderOut_(None)
        fenster.clear()
        if not wallpaper:
            return
        bildschirme = list(AppKit.NSScreen.screens()) if alle_monitore else [AppKit.NSScreen.mainScreen()]
        for bs in bildschirme:
            rahmen = bs.frame()
            f = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                rahmen, AppKit.NSWindowStyleMaskBorderless, AppKit.NSBackingStoreBuffered, False)
            f.setLevel_(Quartz.CGWindowLevelForKey(Quartz.kCGDesktopWindowLevelKey))
            f.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
                                     | AppKit.NSWindowCollectionBehaviorStationary
                                     | AppKit.NSWindowCollectionBehaviorIgnoresCycle)
            f.setIgnoresMouseEvents_(True)
            f.setBackgroundColor_(AppKit.NSColor.blackColor())
            f.setReleasedWhenClosed_(False)
            web = WebKit.WKWebView.alloc().initWithFrame_configuration_(
                ((0, 0), (rahmen.size.width, rahmen.size.height)), WebKit.WKWebViewConfiguration.alloc().init())
            url = Foundation.NSURL.URLWithString_(f"http://127.0.0.1:{int(port)}/hud")
            web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(url))
            f.setContentView_(web)
            f.orderBack_(None)
            fenster.append(f)

    fenster_bauen()
    AppKit.NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
        steuerung, "bildschirme:", AppKit.NSApplicationDidChangeScreenParametersNotification, None)
    Foundation.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        2.0, steuerung, "pruefen:", None, True)
    objc.setVerbose(False)
    app.run()


def hauptprogramm(argv, symbol_pfad=None):
    i = argv.index("--mac-helfer")
    port, eltern = int(argv[i + 1]), int(argv[i + 2])
    wallpaper = argv[i + 3] == "1" if len(argv) > i + 3 else True
    alle = argv[i + 4] == "1" if len(argv) > i + 4 else True
    starten(port, eltern, wallpaper, alle, symbol_pfad)


if __name__ == "__main__":
    hauptprogramm(sys.argv)
