"""Real Windows file drag out of the Alpha DJ Bud window onto a DJ deck.

pywebview on Windows is a WinForms window (pythonnet) with WebView2 inside.
When the DJ presses on a suggestion and moves the mouse, the page calls
`start(track_id)`; we start a standard Windows drag with the audio file, the
same one Explorer makes (a "FileDrop" list), on the window's UI thread. The
DJ software receives it like a drag from Explorer.

Same interface as native_drag (macOS): configure, install, set_rows, status.
"""
import os
import sys
import threading
import time

_lock = threading.Lock()
_state = {"form": None, "resolver": None, "error": None}
_status = {"armed": None, "started": None, "method": "filedrop", "error": None,
           "dragged_events": 0, "result": None}


def _log(*a):
    print("[drag]", *a, file=sys.stderr, flush=True)


def configure(home, resolver, software="djay"):
    _state["resolver"] = resolver


def install(window=None, timeout=3.0):
    """Find the WinForms form of the pywebview window."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            form = getattr(window, "native", None)
            if form is not None:
                _state["form"] = form
                _state["error"] = None
                return True
        except Exception as e:
            _state["error"] = str(e)
        time.sleep(0.1)
    _state["error"] = _state["error"] or "window not ready"
    return False


def set_rows(rows):
    """Not needed on Windows: the page itself says when the drag starts."""
    return True


def status():
    with _lock:
        return dict(_status, monitor=_state["form"] is not None, install_error=_state["error"],
                    current_method="filedrop")


def _effects(DragDropEffects):
    """Copy | Move | Link, like a drag from Explorer."""
    try:
        import System
        import clr
        return System.Enum.ToObject(clr.GetClrType(DragDropEffects), 1 | 2 | 4)
    except Exception:
        return DragDropEffects.Copy


def start(track_id):
    """Start the drag of the track's audio file (called while the mouse
    button is still down). Returns a short status dict."""
    path = _state["resolver"](track_id) if _state["resolver"] else None
    with _lock:
        _status.update({"armed": path, "started": None, "error": None, "result": None})
    if not path or not os.path.exists(path):
        with _lock:
            _status["error"] = "noFile"
        return {"ok": False, "code": "noFile"}
    form = _state["form"]
    if form is None:
        with _lock:
            _status["error"] = "window"
        return {"ok": False, "code": "window"}
    try:
        import clr
        clr.AddReference("System.Windows.Forms")
        from System import Action
        from System.Collections.Specialized import StringCollection
        from System.Windows.Forms import DataObject, DragDropEffects
    except Exception as e:
        with _lock:
            _status["error"] = "noClr: %s" % e
        return {"ok": False, "code": "noClr"}

    result = {}

    def run():
        try:
            files = StringCollection()
            files.Add(os.path.abspath(path))
            data = DataObject()
            data.SetFileDropList(files)
            with _lock:
                _status["started"] = time.time()
            result["effect"] = str(form.DoDragDrop(data, _effects(DragDropEffects)))
        except Exception as e:
            result["error"] = str(e)

    try:
        form.Invoke(Action(run))
    except Exception as e:
        result["error"] = str(e)
    with _lock:
        if result.get("error"):
            _status["error"] = result["error"]
        else:
            # "None" also when the DJ lets go outside a deck: not an error
            _status["result"] = "none" if result.get("effect") == "None" else "dropped"
    _log("drag", path, result)
    return {"ok": not result.get("error"), "result": _status["result"], "error": _status["error"]}
