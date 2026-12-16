"""Alpha DJ Bud launcher for Windows (the Start menu and Desktop shortcuts run
it with pythonw.exe, so no black window opens).

It lives next to the app, in %LOCALAPPDATA%\\Alpha DJ Bud, and starts Bud from
there: the app folder is never the working folder, so an update can replace it.
"""
import os
import sys

HOME = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HOME, "app"))
os.chdir(HOME)
try:
    log = open(os.path.join(HOME, "alpha-dj-bud.log"), "a", buffering=1, encoding="utf-8")
    sys.stdout = sys.stderr = log
except OSError:
    pass

from alpha_dj_bud.app import main  # noqa: E402

main([])
