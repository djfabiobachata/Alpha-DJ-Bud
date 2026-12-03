"""Local HTTP server + background monitor of the DJ software (djay, VirtualDJ,
rekordbox, Serato, Traktor)."""
import json
import mimetypes
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from . import __version__, recommender, software
from .learning import Brain

GENRES = [
    {"id": "bachata", "name": "Bachata"},
    {"id": "salsa", "name": "Salsa"},
    {"id": "zouk", "name": "Zouk"},
]
# names are translated by the UI (event.<id>)
EVENTS = [{"id": "bachata"}, {"id": "salsa"}, {"id": "zouk"}, {"id": "mista"}]
LANGUAGES = ["en", "it", "es"]
MIXED_GENRES = ["bachata", "salsa"]  # mixed nights: Bachata + Salsa (no Zouk)
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def app_home():
    env = os.environ.get("ALPHA_DJ_BUD_HOME")
    if env:
        return os.path.expanduser(env)
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/Alpha DJ Bud")
    return os.path.expanduser("~/.alpha-dj-bud")


def with_bpm(track, bpm):
    """Copy of `track` playing at `bpm` (the tempo set in djay)."""
    from .library_base import Track
    t = Track(track.id, track.title, track.artist, bpm, track.key, track.duration,
              track.comments, track.genre, track.key_source)
    t.djay_title, t.djay_artist = track.djay_title, track.djay_artist
    return t


class AppState:
    def __init__(self, db_path=None):
        self.home = app_home()
        os.makedirs(self.home, exist_ok=True)
        self.settings_path = os.path.join(self.home, "settings.json")
        self.lock = threading.RLock()
        self._save_lock = threading.Lock()
        self.settings = {
            "event": "bachata",
            "genre": "bachata",
            "playlistByGenre": {},
            "options": dict(recommender.DEFAULTS),
            "keyFromComments": False,
            "autoGenre": True,
            "autoUpdateCheck": True,
            "liveBpm": True,        # follow the BPM set in the DJ software (tempo / sync)
            "software": None,       # chosen at the first start: djay, virtualdj, ...
            "libraryPaths": {},     # software -> library location (empty = automatic)
            "playlistsBySoftware": {},  # software -> playlistByGenre
            "traktorPort": 8000,    # Traktor Broadcasting -> Alpha DJ Bud
            "dbPath": db_path,
            "compact": False,
            "language": "en",
        }
        self._load_settings()
        if db_path:   # --db (djay's MediaLibrary.db, also used by the tests)
            self.settings["software"] = self.settings.get("software") or "djay"
            self.settings["libraryPaths"][self.software()] = db_path
        self.brain = Brain(os.path.join(self.home, "brain.json"))
        self.library = None
        self.version = 0
        self.np_source = False
        self.update = {"available": False, "latest": None, "error": None, "checkedAt": None,
                       "installing": False}
        self.window = None  # pywebview window, if any
        self.music = {"ok": False, "error": None, "tracks": 0}
        self.new_set(save=False)
        self._open_library()
        threading.Thread(target=self.music_loop, daemon=True).start()
        self.files = {"ok": False, "tracks": 0, "scanning": False}
        self._files_wake = threading.Event()
        threading.Thread(target=self.files_loop, daemon=True).start()
        self.live = {"bpm": None, "deck": None, "track": None}
        self.live_status = {"ok": False, "error": None}
        threading.Thread(target=self.live_bpm_loop, daemon=True).start()

    # -- settings ----------------------------------------------------------
    def _load_settings(self):
        try:
            with open(self.settings_path, encoding="utf-8") as f:
                saved = json.load(f)
            opts = dict(recommender.DEFAULTS)
            opts.update(saved.get("options") or {})
            self.settings.update(saved)
            self.settings["options"] = opts
            if saved.get("dbPath") and not (saved.get("libraryPaths") or {}).get("djay"):
                self.settings["libraryPaths"] = dict(saved.get("libraryPaths") or {}, djay=saved["dbPath"])
            self.settings.pop("dbPath", None)
            if "software" not in saved and saved.get("playlistByGenre"):
                self.settings["software"] = None   # existing djay user: ask once, djay preselected
        except (OSError, ValueError):
            pass

    def save_settings(self):
        import tempfile
        with self._save_lock:
            data = json.dumps(self.settings, ensure_ascii=False, indent=2)
            fd, tmp = tempfile.mkstemp(dir=self.home, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(tmp, self.settings_path)

    def software(self):
        sw = self.settings.get("software")
        return sw if sw in software.SOFTWARE else "djay"

    def _open_library(self):
        old = getattr(self, "library", None)
        if old is not None:
            old.close()
        self.library = None
        if not self.settings.get("software"):
            return                      # first start: the DJ chooses the software first
        sw = self.software()
        path = software.find(sw, (self.settings.get("libraryPaths") or {}).get(sw))
        if path:
            lib = software.open_library(sw, path, self.settings.get("keyFromComments"),
                                        self.settings.get("traktorPort"))
            lib.refresh(force=True)
            if getattr(self, "music_data", None):
                lib.apple_music = self.music_data
            if getattr(self, "files_data", None):
                lib.local_files = self.files_data
            if lib.apple_music or lib.local_files:
                lib.refresh(force=True)
            self.library = lib

    def choose_software(self, sw):
        """Switch DJ software: remembers each software's playlists per genre."""
        if sw not in software.SOFTWARE:
            return {"ok": False, "code": "unknown"}
        s = self.settings
        old = s.get("software")
        if old:
            s.setdefault("playlistsBySoftware", {})[old] = s.get("playlistByGenre") or {}
        s["playlistByGenre"] = dict((s.get("playlistsBySoftware") or {}).get(sw) or
                                    (s.get("playlistByGenre") if old is None else {}) or {})
        s["software"] = sw
        self.save_settings()
        restart = old is not None and old != sw and self.window is not None
        if restart:
            from . import updater
            threading.Timer(0.8, updater.restart, args=(self.home,)).start()
        else:
            self.new_set()
            self._open_library()
        self.version += 1
        return {"ok": True, "restart": restart}

    # -- ⟳ other suggestions -------------------------------------------------
    ROTATION_MINUTES = 30

    def rotation_levels(self):
        """{track id: level} of the tracks pushed down with ⟳ in the last 30 min."""
        limit = time.time() - self.ROTATION_MINUTES * 60
        self.rotated = {t: v for t, v in self.rotated.items() if v[1] >= limit}
        return {t: v[0] for t, v in self.rotated.items()}

    def rotate_suggestions(self):
        """Push the suggestions on screen to the bottom: other suitable tracks
        come up. Not a dislike: Bud Brain learns nothing from it."""
        if not self.shown:
            return
        self.rotation_round += 1
        now = time.time()
        for tid in self.shown:
            self.rotated[tid] = [self.rotation_round, now]

    # -- set / session -------------------------------------------------------
    def new_set(self, save=True):
        with self.lock:
            self.set_start = time.time()
            self.set_id = "set:%d" % int(self.set_start)
            self.played = []          # track ids in this set
            self.hidden = set()
            self.rotated = {}         # ⟳ button: track id -> [round, time]
            self.rotation_round = 0
            self.current_id = None
            self.current_source = None
            self.current_deck = None
            self.last_history_time = 0
            self._history_checked = False
            self._np_last = None
            self.np_unmatched = None
            self.shown = []
            self.version += 1

    def end_set(self):
        with self.lock:
            summary = {"tracks": len(self.played), "genre": self.settings["genre"]}
            if len(self.played) >= 2:
                self.brain.end_set(self.settings["genre"])
            self.new_set()
            return summary

    def pool(self, genre=None):
        genre = genre or self.settings["genre"]
        pid = self.settings["playlistByGenre"].get(genre)
        if not self.library or not pid:
            return []
        return self.library.tracks_in(pid)

    def set_current(self, track_id, source, learn=True, deck=None):
        """Make `track_id` the playing track and learn from the transition."""
        with self.lock:
            if not self.library:
                return
            new = self.library.get(track_id)
            if deck is not None:
                self.current_deck = deck
            if new is None or track_id == self.current_id:
                return
            if self.settings.get("autoGenre"):
                self._maybe_switch_genre(track_id)
            prev = self.library.get(self.current_id) if self.current_id else None
            if learn:
                self.brain.observe(self.settings["genre"], prev, new, self.shown, set_id=self.set_id)
            self.current_id = track_id
            self.live = {"bpm": None, "deck": None, "track": None}
            self.current_source = source
            self.played.append(track_id)
            self.version += 1

    def _maybe_switch_genre(self, track_id):
        allowed = MIXED_GENRES if self.settings["event"] == "mista" else [self.settings["event"]]
        cur = self.settings["genre"]
        if track_id in set(self.pool(cur)):
            return
        for g in allowed:
            if g != cur and track_id in set(self.pool(g)):
                self.settings["genre"] = g
                self.save_settings()
                return

    # -- background monitor ----------------------------------------------------
    def poll(self):
        if self.library is None:
            if not self.settings.get("software"):
                return
            self._open_library()
            if self.library is None:
                return
        with self.lock:  # never rebuild the library while a request is reading it
            changed = self.library.refresh()
        np_active = self._poll_now_playing()
        if np_active:
            if changed:
                self.version += 1
            return
        if not changed and self._history_checked:
            return
        self._history_checked = True
        try:
            hist = self.library.history(since_unix=self.set_start - 6 * 3600, limit=30)
        except Exception as e:
            self.library.error = "cannot read the history: %s" % e
            return
        fresh = [h for h in hist if h["time"] > self.last_history_time]
        if fresh:
            self.last_history_time = fresh[-1]["time"]
            before = [h for h in fresh if h["time"] < self.set_start]
            during = [h for h in fresh if h["time"] >= self.set_start]
            if before and not during and self.current_id is None:
                # track that was already playing when the set started
                self.set_current(before[-1]["track_id"], "app", learn=False, deck=before[-1]["deck"])
            for h in during:
                self.set_current(h["track_id"], "app", deck=h["deck"])
        if changed:
            self.version += 1

    # -- Apple Music library -------------------------------------------------
    def load_music(self):
        from . import music_library
        try:
            data = music_library.load()
            self.music = {"ok": True, "error": None, "tracks": len(data["tracks"]),
                          "playlists": len(data["playlists"]), "method": data.get("method")}
            self.music_data = data
            if self.library:
                with self.lock:
                    self.library.set_apple_music(data)
        except music_library.MusicLibraryError as e:
            self.music = {"ok": False, "error": str(e), "tracks": 0}
        except Exception as e:
            self.music = {"ok": False, "error": "failed: %s" % e, "tracks": 0}
        self.version += 1

    def music_loop(self, every=600):
        while True:
            if self.library is not None:
                self.load_music()
                if str(self.music.get("error") or "").startswith("notMac"):
                    return
            time.sleep(every if self.music.get("ok") else 60)

    # -- live BPM from the DJ software's decks ------------------------------------
    def live_bpm_loop(self, interval=1.0):
        from .deck_reader import DeckReader, DeckReaderError
        reader = DeckReader(software.bundles(self.software()))
        prompted = False
        while True:
            try:
                tid = self.current_id
                track = self.library.get(tid) if (self.library and tid) else None
                if not self.settings.get("liveBpm", True) or track is None:
                    time.sleep(2)
                    continue
                deck, bpm = reader.live_bpm(track.djay_title, expected=track.bpm)
                self.live_status = {"ok": bpm is not None, "error": None, "info": reader.info,
                                    "bpm": bpm, "title": track.djay_title}
                if bpm and track.bpm and not (0.5 * track.bpm <= bpm <= 2.0 * track.bpm):
                    bpm = None  # not plausible for this track: ignore
                old = self.live.get("bpm") if self.live.get("track") == tid else None
                changed = (old is None) != (bpm is None) or bool(bpm and old and abs(bpm - old) >= 0.05)
                if tid == self.current_id and changed:
                    self.live = {"bpm": bpm, "deck": deck, "track": tid}
                    if deck is not None:
                        self.current_deck = deck
                    self.version += 1
                time.sleep(interval)
            except DeckReaderError as e:
                self.live_status = {"ok": False, "error": e.code}
                if e.code == "noPermission" and not prompted:
                    prompted = True
                    try:
                        reader.permission(prompt=True)
                    except Exception:
                        pass
                time.sleep(60 if e.code in ("notMac", "noPyobjc") else 4)
            except Exception as e:
                self.live_status = {"ok": False, "error": "failed", "detail": str(e)}
                time.sleep(4)

    # -- folders on the Mac -------------------------------------------------------
    def scan_folders(self):
        from . import local_files
        folders = list(self.settings.get("folders") or [])
        self.files = dict(self.files, scanning=True)
        self.version += 1
        try:
            data = local_files.scan(folders, os.path.join(self.home, "files-cache.json"))
            self.files = {"ok": True, "tracks": len(data["files"]), "folders": len(folders), "scanning": False}
            self.files_data = data if folders else None
            if self.library:
                with self.lock:
                    self.library.set_local_files(self.files_data)
        except Exception as e:
            self.files = {"ok": False, "error": str(e), "tracks": 0, "scanning": False}
        self.version += 1

    def files_loop(self, every=600):
        while True:
            if self.library is not None and self.settings.get("folders"):
                self.scan_folders()
            self._files_wake.wait(every)
            self._files_wake.clear()

    # -- updates -------------------------------------------------------------
    def check_update(self):
        from . import updater
        try:
            info = updater.check()
            self.update.update({"available": info["available"], "latest": info["latest"],
                                "notes": info["notes"], "url": info["url"], "error": None,
                                "checkedAt": time.time()})
            self._update_info = info
        except updater.UpdateError as e:
            self.update.update({"error": e.code, "checkedAt": time.time()})
        except Exception as e:
            self.update.update({"error": "network", "detail": str(e), "checkedAt": time.time()})
        self.update["installedApp"] = bool(updater.installed_app_dir(self.home))
        self.version += 1
        return dict(self.update)

    def update_loop(self, first_delay=5, every=6 * 3600):
        time.sleep(first_delay)
        while True:
            if self.settings.get("autoUpdateCheck", True):
                self.check_update()
            time.sleep(every)

    def install_update(self):
        from . import updater
        self.update["installing"] = True
        try:
            v = updater.install(self.home, getattr(self, "_update_info", None))
        except updater.UpdateError as e:
            self.update["installing"] = False
            return {"ok": False, "code": e.code, "detail": e.detail}
        except Exception as e:
            self.update["installing"] = False
            return {"ok": False, "code": "failed", "detail": str(e)}
        threading.Timer(1.0, updater.restart, args=(self.home,)).start()
        return {"ok": True, "version": v}

    def _poll_now_playing(self):
        """The track on air as the DJ software reports it (djay: NowPlaying.txt,
        VirtualDJ / Serato / rekordbox: their live history, Traktor: Broadcasting).
        When it is recent, it is the source of truth (history only as fallback)."""
        mtime, info = self.library.read_now_playing()
        if mtime is None or time.time() - mtime > 12 * 3600:
            self.np_source = False
            return False
        self.np_source = True
        key = (info.get("title"), info.get("artist"), info.get("path"), info.get("track_id"))
        if key == self._np_last:
            return True
        self._np_last = key
        tid = self.library.match_now_playing(info, set(self.pool()))
        if tid:
            deck = info.get("deck")
            try:
                for h in ([] if deck is not None else reversed(self.library.history(limit=20))):
                    if h["track_id"] == tid:
                        deck = h["deck"]
                        break
            except Exception:
                pass
            learn = mtime >= self.set_start or self.current_id is not None
            self.set_current(tid, "app", learn=learn, deck=deck)
        else:
            print("now playing not in library:", key, file=sys.stderr)
            self.np_unmatched = {"title": info.get("title"), "artist": info.get("artist")}
            self.version += 1
        return True

    def monitor(self, interval=1.5):
        while True:
            try:
                self.poll()
            except Exception as e:  # never let the thread die
                print("monitor:", e, file=sys.stderr)
            time.sleep(interval)

    # -- views -------------------------------------------------------------
    def snapshot(self):
        with self.lock:
            lib = self.library
            genre = self.settings["genre"]
            current = lib.get(self.current_id) if (lib and self.current_id) else None
            live = self.live if (current and self.live.get("track") == current.id
                                 and self.settings.get("liveBpm", True)) else {}
            analyzed_bpm = current.bpm if current else None
            if live.get("bpm") and current:
                current = with_bpm(current, live["bpm"])
            pool = self.pool()
            suggestions, stats = ([], {})
            if lib and current:
                suggestions, stats = recommender.recommend(
                    lib, current, pool, self.played, self.brain, genre,
                    self.settings["options"], self.hidden, self.set_id, self.rotation_levels())
            self.shown = [s["id"] for s in suggestions]
            for item in suggestions:
                fp = lib.file_path(item["id"]) if lib.has_file(item["id"]) else None
                item["hasFile"] = bool(fp)
                item["fileUrl"] = ("file://" + quote(fp)) if fp else None
            played = [lib.get(t).to_dict() for t in self.played[-12:] if lib and lib.get(t)]
            cur = current.to_dict() if current else None
            if cur:
                cur["bpmAnalyzed"] = round(analyzed_bpm, 1) if analyzed_bpm else None
                cur["bpmLive"] = bool(live.get("bpm"))
            if cur:
                cur["source"] = self.current_source
                cur["deck"] = self.current_deck if self.current_source == "app" else None
                cur["inPool"] = self.current_id in set(pool)
            return {
                "app": {"name": "Alpha DJ Bud", "version": __version__},
                "version": self.version,
                "events": EVENTS,
                "genres": GENRES,
                "mixedGenres": MIXED_GENRES,
                "event": self.settings["event"],
                "genre": genre,
                "playlistByGenre": self.settings["playlistByGenre"],
                "playlists": lib.tree() if lib else [],
                "poolSize": len(pool),
                "current": cur,
                "played": played,
                "suggestions": suggestions,
                "filterStats": stats,
                "brain": self.brain.stats(genre),
                "options": self.settings["options"],
                "bpmTolerance": dict(recommender.DEFAULTS["bpmToleranceByGenre"],
                                     **(self.settings["options"].get("bpmToleranceByGenre") or {})).get(genre),
                "keyFromComments": self.settings["keyFromComments"],
                "language": self.settings.get("language", "en"),
                "languages": LANGUAGES,
                "autoGenre": self.settings["autoGenre"],
                "update": self.update,
                "nowPlayingFile": self.np_source,
                "music": self.music,
                "liveBpm": self.settings.get("liveBpm", True),
                "liveStatus": self.live_status,
                "files": self.files,
                "folders": self.settings.get("folders") or [],
                "nowPlayingUnmatched": self.np_unmatched,
                "autoUpdateCheck": self.settings.get("autoUpdateCheck", True),
                "compact": self.settings["compact"],
                "hasWindow": self.window is not None,
                "software": self.software_info(),
                "db": {
                    "path": lib.path if lib else None,
                    "ok": bool(lib) and not lib.error,
                    "error": (lib.error if lib else "notFound"),
                    "tracks": len(lib.tracks) if lib else 0,
                },
            }

    def software_info(self):
        sw = self.software()
        lib = self.library
        info = {
            "id": sw, "name": software.name(sw),
            "chosen": bool(self.settings.get("software")),
            "path": (self.settings.get("libraryPaths") or {}).get(sw) or "",
            "hint": software.SOFTWARE[sw]["hint"],
            "traktorPort": self.settings.get("traktorPort") or 8000,
            "list": [{"id": k, "name": software.name(k)} for k in software.ORDER],
        }
        if sw == "traktor":
            b = getattr(lib, "broadcast", None)
            info["broadcast"] = dict(b.status, port=b.port) if b else None
        if sw == "rekordbox" and lib is not None:
            info["xml"] = lib.path.lower().endswith(".xml")
        return info

    def detect_software(self):
        """Which DJ software have a library on this Mac (for the first start)."""
        out = {}
        for k in software.ORDER:
            try:
                out[k] = bool(software.find(k))
            except Exception:
                out[k] = False
        return out

    def search(self, q, everywhere=False):
        lib = self.library
        if not lib:
            return []
        q = (q or "").lower().strip()
        with self.lock:
            ids = list(lib.tracks) if everywhere else self.pool()
        out = []
        for tid in ids:
            t = lib.get(tid)
            if t and (not q or q in t.title.lower() or q in t.artist.lower()):
                out.append(t.to_dict())
            if len(out) >= 60:
                break
        return out

    # -- actions -------------------------------------------------------------
    def action(self, name, body):
        s = self.settings
        if name == "update-check":     # network: don't hold the lock
            return self.check_update()
        if name == "update-install":
            return self.install_update()
        with self.lock:
            if name == "event":
                s["event"] = body["event"]
                if body["event"] != "mista":
                    s["genre"] = body["event"]
                elif s["genre"] not in MIXED_GENRES:
                    s["genre"] = MIXED_GENRES[0]
            elif name == "genre":
                g = body["genre"]
                s["genre"] = g
                # clicking a genre outside the current night switches the night too
                if s["event"] == "mista" and g not in MIXED_GENRES:
                    s["event"] = g
                elif s["event"] != "mista" and s["event"] != g:
                    s["event"] = "mista" if (g in MIXED_GENRES and s["event"] in MIXED_GENRES) else g
            elif name == "playlist":
                s["playlistByGenre"][body.get("genre") or s["genre"]] = body["id"]
            elif name == "current":
                self.set_current(body["id"], "manual")
            elif name == "refresh":
                self.rotate_suggestions()
            elif name == "hide":
                self.hidden.add(body["id"])
            elif name == "like":
                self.brain.feedback(s["genre"], body["id"], int(body.get("value", 1)))
            elif name == "options":
                for k, v in (body.get("options") or {}).items():
                    if k in recommender.DEFAULTS:
                        s["options"][k] = v
                if body.get("language") in LANGUAGES:
                    s["language"] = body["language"]
                for k in ("keyFromComments", "autoGenre", "autoUpdateCheck", "liveBpm"):
                    if k in body:
                        s[k] = bool(body[k])
                if "keyFromComments" in body and self.library:
                    self.library.key_from_comments = s["keyFromComments"]
                    self.library.refresh(force=True)
                if "dbPath" in body:
                    s.setdefault("libraryPaths", {})[self.software()] = body["dbPath"] or None
                    self._open_library()
                if "traktorPort" in body:
                    try:
                        port = int(body["traktorPort"])
                    except (TypeError, ValueError):
                        port = 8000
                    if 1024 <= port <= 65535 and port != s.get("traktorPort"):
                        s["traktorPort"] = port
                        if self.software() == "traktor":
                            self._open_library()
            elif name == "software":
                return self.choose_software(body.get("id"))
            elif name == "folders":
                folders = list(s.get("folders") or [])
                add, rem = body.get("add"), body.get("remove")
                if add:
                    add = os.path.expanduser(add.strip())
                    if not os.path.isdir(add):
                        return {"ok": False, "code": "notFolder"}
                    if add not in folders:
                        folders.append(add)
                if rem in folders:
                    folders.remove(rem)
                s["folders"] = folders
                if not folders and self.library:
                    self.files_data = None
                    self.library.set_local_files(None)
                self._files_wake.set()
            elif name == "music-retry":
                threading.Thread(target=self.load_music, daemon=True).start()
            elif name == "newset":
                self.new_set()
            elif name == "endset":
                result = self.end_set()
                self.save_settings()
                return result
            elif name == "import-history":
                if not self.library:
                    return {"imported": 0}
                n = self.brain.import_sessions(s["genre"], self.library.history_sessions(),
                                               self.library, self.pool())
                self.version += 1
                return {"imported": n}
            elif name == "window":
                self.remember_window()
                s["compact"] = bool(body.get("compact"))
                self.apply_window()
            else:
                raise KeyError(name)
            self.version += 1
            self.save_settings()
            return {"ok": True}

    def track_file(self, track_id):
        return self.library.file_path(track_id) if self.library else None

    # -- window position / size (one frame for the normal window, one for MINI) --
    DEFAULT_FRAMES = {"normal": (1080, 760), "mini": (300, 480)}

    def window_mode(self):
        return "mini" if self.settings.get("compact") else "normal"

    def window_frame(self, mode, screens=None):
        """Saved frame for `mode`, kept on a visible screen; None = default."""
        f = (self.settings.get("windowFrames") or {}).get(mode)
        w, h = self.DEFAULT_FRAMES[mode]
        if not f:
            return {"x": None, "y": None, "w": w, "h": h}
        w, h = max(240, int(f.get("w", w))), max(260, int(f.get("h", h)))
        x, y = f.get("x"), f.get("y")
        if screens and x is not None and y is not None:
            on = [sc for sc in screens
                  if sc["x"] <= x + 40 <= sc["x"] + sc["w"] and sc["y"] <= y + 20 <= sc["y"] + sc["h"]]
            if not on:
                x = y = None  # that screen is gone: let the system place it
            else:
                sc = on[0]
                w, h = min(w, sc["w"]), min(h, sc["h"])
                x = min(max(x, sc["x"]), sc["x"] + sc["w"] - w)
                y = min(max(y, sc["y"]), sc["y"] + sc["h"] - h)
        return {"x": x, "y": y, "w": w, "h": h}

    def _screens(self):
        try:
            import webview
            return [{"x": sc.x, "y": sc.y, "w": sc.width, "h": sc.height} for sc in webview.screens]
        except Exception:
            return None

    def remember_window(self, *_):
        """Called when the window moves or is resized by the DJ."""
        w = self.window
        if w is None or time.time() < getattr(self, "_ignore_window_until", 0):
            return
        try:
            frame = {"x": int(w.x), "y": int(w.y), "w": int(w.width), "h": int(w.height)}
        except Exception:
            return
        self.settings.setdefault("windowFrames", {})[self.window_mode()] = frame
        self._frames_dirty = time.time()

    def save_frames_loop(self):
        while True:
            time.sleep(1.0)
            t = getattr(self, "_frames_dirty", 0)
            if t and time.time() - t > 0.8:
                self._frames_dirty = 0
                try:
                    self.save_settings()
                except Exception:
                    pass

    def apply_window(self):
        w = self.window
        if w is None:
            return
        try:
            mode = self.window_mode()
            f = self.window_frame(mode, self._screens())
            self._ignore_window_until = time.time() + 1.0
            w.on_top = mode == "mini"
            w.resize(f["w"], f["h"])
            if f["x"] is not None:
                w.move(f["x"], f["y"])
        except Exception as e:
            print("window:", e, file=sys.stderr)


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            if not isinstance(body, (bytes, bytearray)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/api/state":
                try:
                    return self._send(200, state.snapshot())
                except Exception as e:
                    print("state:", repr(e), file=sys.stderr)
                    return self._send(500, {"error": str(e)})
            if u.path == "/api/search":
                q = parse_qs(u.query)
                return self._send(200, state.search(q.get("q", [""])[0], q.get("all", ["0"])[0] == "1"))
            if u.path == "/api/software":
                return self._send(200, state.detect_software())
            if u.path == "/api/fileurl":
                tid = parse_qs(u.query).get("id", [""])[0]
                p = state.track_file(tid)
                return self._send(200, {"path": p, "exists": bool(p and os.path.exists(p))})
            if u.path == "/api/file":
                tid = parse_qs(u.query).get("id", [""])[0]
                p = state.track_file(tid)
                if not p or not os.path.isfile(p):
                    return self._send(404, {"error": "file not found"})
                ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(os.path.getsize(p)))
                self.end_headers()
                with open(p, "rb") as f:
                    while True:
                        chunk = f.read(1 << 16)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                return
            path = "index.html" if u.path in ("", "/") else u.path.lstrip("/")
            full = os.path.normpath(os.path.join(WEB_DIR, path))
            if not full.startswith(WEB_DIR) or not os.path.isfile(full):
                return self._send(404, {"error": "not found"})
            with open(full, "rb") as f:
                data = f.read()
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, data, ctype)

        def do_POST(self):
            u = urlparse(self.path)
            if not u.path.startswith("/api/"):
                return self._send(404, {"error": "not found"})
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                return self._send(200, state.action(u.path[5:], body))
            except KeyError as e:
                return self._send(400, {"error": "unknown action or missing data: %s" % e})
            except Exception as e:
                return self._send(500, {"error": str(e)})

    return Handler


def start_server(state, port=0):
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    threading.Thread(target=state.monitor, daemon=True).start()
    threading.Thread(target=state.update_loop, daemon=True).start()
    return httpd
