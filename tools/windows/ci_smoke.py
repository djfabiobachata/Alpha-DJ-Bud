"""Windows check for GitHub Actions: opens the real Alpha DJ Bud window
(pywebview + WebView2), sets its icon and starts a file drag from it.
Nobody holds the mouse button, so the drag ends at once ('none'), but every
Windows piece is used. Prints a JSON report and exits 1 on errors."""
import json
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else os.getcwd())
import webview  # noqa: E402

from alpha_dj_bud import app, native_drag_win  # noqa: E402

report = {}
song = os.path.join(tempfile.mkdtemp(), "Romeo Santos - Imitadora.mp3")
with open(song, "wb") as f:
    f.write(b"ID3")


def work(window):
    try:
        time.sleep(3)
        report["native"] = type(window.native).__name__
        app.set_windows_icon(window)
        native_drag_win.configure(tempfile.gettempdir(), lambda tid: song)
        report["installed"] = native_drag_win.install(window)
        report["drag"] = native_drag_win.start("t1")
        report["status"] = native_drag_win.status()
        report["js"] = window.evaluate_js("document.title")
    except Exception as e:
        report["error"] = repr(e)
    finally:
        window.destroy()


app.brand_windows_process()
w = webview.create_window("Alpha DJ Bud test", html="<title>ok</title><p>test</p>", on_top=True)
guard = threading.Timer(60, lambda: os._exit(3))   # never hang the check
guard.daemon = True
guard.start()
webview.start(work, w)
guard.cancel()
print(json.dumps(report, indent=1, default=str))
ok = report.get("installed") and report.get("drag", {}).get("ok") and not report.get("error")
sys.exit(0 if ok else 1)
