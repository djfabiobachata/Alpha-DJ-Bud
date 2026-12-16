"""Entry point: starts the local server and opens the Alpha DJ Bud window.

Window priority:
  1. pywebview (native window: Cocoa on Mac, WinForms + WebView2 on Windows;
     it can stay on top of the DJ software in compact mode)
  2. Google Chrome / Edge / Brave in "app" mode (small chromeless window)
  3. default browser
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
import webbrowser

from .server import AppState, start_server

CHROME_APPS = [
    os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
    os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
    os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
]


def _open_chrome_app(url, compact):
    w, h = (360, 560) if compact else (1080, 760)
    for exe in CHROME_APPS + [shutil.which("google-chrome") or ""]:
        if exe and os.path.exists(exe):
            profile = os.path.join(os.path.expanduser("~"), ".alpha-dj-bud-browser")
            subprocess.Popen([exe, "--app=" + url, "--window-size=%d,%d" % (w, h),
                              "--user-data-dir=" + profile, "--no-first-run"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    return False


ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")


def brand_macos_process():
    """Show 'Alpha DJ Bud' and its icon instead of 'Python' in the menu bar
    and Dock. Must run before the window is created."""
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApplication, NSImage
        from Foundation import NSBundle
        info = NSBundle.mainBundle().infoDictionary()
        if info is not None:
            info["CFBundleName"] = "Alpha DJ Bud"
            info["CFBundleDisplayName"] = "Alpha DJ Bud"
        app = NSApplication.sharedApplication()
        icon = os.path.join(ASSETS, "AppIcon.icns")
        if os.path.exists(icon):
            img = NSImage.alloc().initWithContentsOfFile_(icon)
            if img is not None:
                app.setApplicationIconImage_(img)
    except Exception as e:  # cosmetic only
        print("branding:", e)


def drag_module():
    """The native drag for this system (Mac: Cocoa, Windows: WinForms)."""
    if sys.platform == "win32":
        from . import native_drag_win as m
    else:
        from . import native_drag as m
    return m


def brand_windows_process():
    """Own taskbar entry and icon instead of Python's (before the window opens)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AlphaDJBud.App")
    except Exception as e:
        print("branding:", e)


def set_windows_icon(window):
    if sys.platform != "win32":
        return
    try:
        import clr
        clr.AddReference("System.Drawing")
        from System.Drawing import Icon
        from System import Action
        ico = os.path.join(ASSETS, "AppIcon.ico")
        form = window.native
        if form is not None and os.path.exists(ico):
            form.Invoke(Action(lambda: setattr(form, "Icon", Icon(ico))))
    except Exception as e:
        print("icon:", e)


class JsApi:
    """Functions the page can call through window.pywebview.api (native window)."""

    def __init__(self, state):
        self._state = state

    def platform(self):
        return "win" if sys.platform == "win32" else "mac"

    def drag_status(self):
        return drag_module().status()

    def start_drag(self, track_id):
        """Windows: the page starts the drag (mouse still down)."""
        m = drag_module()
        if not hasattr(m, "start"):
            return {"ok": False, "code": "notHere"}
        return m.start(track_id)

    def pick_folder(self):
        """Native folder chooser (Finder)."""
        import webview
        try:
            res = self._state.window.create_file_dialog(webview.FOLDER_DIALOG, allow_multiple=True)
        except Exception:
            res = None
        return list(res or [])

    def set_drag_rows(self, rows):
        drag_module().set_rows(rows)
        return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Alpha DJ Bud")
    ap.add_argument("--db", help="path to MediaLibrary.db (optional)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--browser", action="store_true", help="open in the browser instead of the native window")
    ap.add_argument("--no-window", action="store_true", help="start the server only")
    args = ap.parse_args(argv)

    state = AppState(args.db)
    try:
        httpd = start_server(state, args.port)
    except OSError:
        httpd = start_server(state, 0)  # port busy: pick a free one
    url = "http://127.0.0.1:%d/" % httpd.server_address[1]
    print("Alpha DJ Bud running at", url)
    if state.library:
        print("%s library:" % state.software(), state.library.path)
    else:
        print("WARNING: DJ software library not found (or not chosen yet)")

    if args.no_window:
        _wait()
        return

    if not args.browser:
        try:
            import webview  # pywebview
            brand_macos_process()
            brand_windows_process()
            compact = state.settings.get("compact")
            f = state.window_frame(state.window_mode(), state._screens())
            kw = {"x": f["x"], "y": f["y"]} if f["x"] is not None else {}
            state.window = webview.create_window(
                "Alpha DJ Bud", url, width=f["w"], height=f["h"], min_size=(240, 260),
                js_api=JsApi(state), on_top=bool(compact), background_color="#0b0b0f", **kw)
            try:  # remember where the DJ puts the window, for normal and MINI separately
                state.window.events.moved += state.remember_window
                state.window.events.resized += state.remember_window
            except Exception as e:
                print("window events:", e)
            import threading as _t
            _t.Thread(target=state.save_frames_loop, daemon=True).start()
            def _after_start():
                set_windows_icon(state.window)
                try:
                    m = drag_module()
                    m.configure(state.home, state.track_file, state.software())
                    m.install(state.window) if sys.platform == "win32" else m.install()
                except Exception as e:
                    print("drag:", e)
            webview.start(_after_start)
            return
        except ImportError:
            print("pywebview not installed: using the browser in app mode.")
        except Exception as e:
            print("Native window not available (%s): using the browser." % e)

    if not _open_chrome_app(url, state.settings.get("compact")):
        webbrowser.open(url)
    _wait()


def _wait():
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main(sys.argv[1:])
