"""Where things are on Mac and on Windows.

Everything that depends on the operating system's folders, drive letters and
file paths goes through here, so the readers stay the same on both systems.
"""
import glob
import ntpath
import os
import posixpath
import string
import sys
import unicodedata
from urllib.parse import quote, unquote, urlparse

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"


def home(*parts):
    return os.path.join(os.path.expanduser("~"), *parts)


def _known_folder(guid):
    """Real path of a Windows known folder (follows OneDrive redirection)."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD),
                        ("d", ctypes.c_ubyte * 8)]

        g = GUID()
        ctypes.oledll.ole32.CLSIDFromString(guid, ctypes.byref(g))
        p = ctypes.c_wchar_p()
        ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p))
        out = p.value
        ctypes.windll.ole32.CoTaskMemFree(p)
        return out
    except Exception:
        return None


def music_dir():
    if IS_WIN:
        return _known_folder("{4BD8D571-6D19-48D3-BE97-422220080E43}") or home("Music")
    return home("Music")


def documents_dir():
    if IS_WIN:
        return _known_folder("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}") or home("Documents")
    return home("Documents")


def appdata():
    """Roaming application data (Windows) / Application Support (Mac)."""
    if IS_WIN:
        return os.environ.get("APPDATA") or home("AppData", "Roaming")
    if IS_MAC:
        return home("Library", "Application Support")
    return os.environ.get("XDG_CONFIG_HOME") or home(".config")


def local_appdata():
    if IS_WIN:
        return os.environ.get("LOCALAPPDATA") or home("AppData", "Local")
    return appdata()


def app_home():
    """Alpha DJ Bud's own folder (settings, learning, the installed app)."""
    env = os.environ.get("ALPHA_DJ_BUD_HOME")
    if env:
        return os.path.expanduser(env)
    if IS_MAC:
        return home("Library", "Application Support", "Alpha DJ Bud")
    if IS_WIN:
        return os.path.join(local_appdata(), "Alpha DJ Bud")
    return home(".alpha-dj-bud")


def drives():
    """Roots of the external drives: /Volumes/<name> on Mac, D:\\, E:\\... on Windows."""
    if IS_WIN:
        system = (os.environ.get("SystemDrive") or "C:").upper()
        out = []
        try:
            import ctypes
            mask = ctypes.windll.kernel32.GetLogicalDrives()
        except Exception:
            mask = 0
        for i, letter in enumerate(string.ascii_uppercase):
            if mask & (1 << i) and letter + ":" != system:
                out.append(letter + ":\\")
        return out
    return sorted(p for p in glob.glob("/Volumes/*") if os.path.realpath(p) != "/")


def system_root():
    """Root of the system disk: / on Mac, C:\\ on Windows."""
    if IS_WIN:
        return (os.environ.get("SystemDrive") or "C:") + "\\"
    return "/"


def read_text(path):
    """Text of a small file written by another program, whatever its encoding:
    UTF-8 / UTF-16 (with or without BOM) or the old Windows encoding."""
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    if len(data) > 3 and data[1:2] == b"\x00" and data[3:4] == b"\x00":
        return data.decode("utf-16-le", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


# -- paths and file URLs ----------------------------------------------------------
def norm(p, win=None):
    """Path in the form used to compare files: Unicode NFC; on Windows also
    case-insensitive with backslashes ('C:/Music/A.mp3' == 'c:\\music\\a.mp3')."""
    win = IS_WIN if win is None else win
    p = unicodedata.normalize("NFC", p or "")
    if win and p:
        p = ntpath.normcase(ntpath.normpath(p))
    return p


def join_root(root, rel, win=None):
    """A path relative to a drive root ('Users/x/a.mp3' + 'D:\\')."""
    win = IS_WIN if win is None else win
    rel = rel or ""
    if win:
        if ntpath.splitdrive(rel)[0] or rel.startswith("\\\\"):
            return ntpath.normpath(rel)
        return ntpath.normpath(ntpath.join(root, rel.lstrip("/\\")))
    if rel.startswith("/"):
        return rel
    return posixpath.join(root, rel)


def to_file_url(path, win=None):
    win = IS_WIN if win is None else win
    if win:
        p = (path or "").replace("\\", "/")
        if p.startswith("//"):            # \\server\share\...
            return "file:" + quote(p)
        return "file:///" + quote(p, safe="/:")
    return "file://" + quote(path or "")


def from_file_url(url, win=None):
    """Local path of a file:// URL, or None."""
    win = IS_WIN if win is None else win
    if not url or not url.startswith("file:"):
        return None
    u = urlparse(url)
    p = unquote(u.path)
    if win:
        if u.netloc and u.netloc not in ("", "localhost"):
            return "\\\\" + u.netloc + p.replace("/", "\\")
        if len(p) >= 3 and p[0] == "/" and p[2] == ":":
            p = p[1:]
        return ntpath.normpath(p)
    return p
