"""Windows: paths, drive letters, file URLs and the iTunes / Apple Music XML.
The helpers take win=True, so these checks also run on Mac and Linux; the
tests marked 'Windows only' run on the real Windows machine of GitHub."""
import os
import plistlib
import sys
import tempfile
import unittest

from alpha_dj_bud import paths
from alpha_dj_bud.library_base import file_id


class PathsTest(unittest.TestCase):
    def test_norm_ignores_case_and_slashes_on_windows(self):
        a = paths.norm(r"C:/Users/Fabio/Music/Bachata/A.mp3", win=True)
        b = paths.norm(r"c:\users\fabio\music\bachata\a.mp3", win=True)
        self.assertEqual(a, b)
        self.assertNotEqual(paths.norm("/Music/A.mp3", win=False), paths.norm("/music/a.mp3", win=False))

    def test_join_root(self):
        self.assertEqual(paths.join_root("D:\\", "Music/Salsa/x.mp3", win=True), r"D:\Music\Salsa\x.mp3")
        self.assertEqual(paths.join_root("C:\\", "E:/a.mp3", win=True), r"E:\a.mp3")
        self.assertEqual(paths.join_root("/", "Users/a.mp3", win=False), "/Users/a.mp3")
        self.assertEqual(paths.join_root("/Volumes/USB", "Music/a.mp3", win=False), "/Volumes/USB/Music/a.mp3")

    def test_file_urls(self):
        p = r"C:\Users\Fabio\Música\Bachata\Romeo Santos - Imitadora.mp3"
        u = paths.to_file_url(p, win=True)
        self.assertTrue(u.startswith("file:///C:/Users/Fabio/M%C3%BAsica/"))
        self.assertEqual(paths.from_file_url(u, win=True), p)
        self.assertEqual(paths.from_file_url("file://localhost/D:/Music/a%20b.mp3", win=True), r"D:\Music\a b.mp3")
        self.assertEqual(paths.from_file_url("file://nas/share/a.mp3", win=True), r"\\nas\share\a.mp3")
        self.assertEqual(paths.from_file_url("file:///Users/x/a%20b.mp3", win=False), "/Users/x/a b.mp3")

    def test_traktor_windows_location(self):
        from alpha_dj_bud.traktor_library import location_path
        loc = {"VOLUME": "D:", "DIR": "/:Music/:Salsa/:", "FILE": "Idilio.mp3"}
        path, key = location_path(loc, win=True)
        self.assertEqual(path, r"D:\Music\Salsa\Idilio.mp3")
        self.assertEqual(key, "D:/:Music/:Salsa/:Idilio.mp3")

    def test_app_home(self):
        old = os.environ.pop("ALPHA_DJ_BUD_HOME", None)
        try:
            h = paths.app_home()
            if sys.platform == "win32":
                self.assertTrue(h.lower().endswith(r"appdata\local\alpha dj bud"), h)
            elif sys.platform == "darwin":
                self.assertTrue(h.endswith("Application Support/Alpha DJ Bud"), h)
        finally:
            if old is not None:
                os.environ["ALPHA_DJ_BUD_HOME"] = old

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_same_file_written_differently_is_one_track(self):
        self.assertEqual(file_id(r"C:\Music\A.mp3"), file_id("c:/music/a.mp3"))

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_windows_folders(self):
        self.assertTrue(os.path.isdir(paths.music_dir()) or paths.music_dir().lower().endswith("music"))
        self.assertTrue(paths.system_root().endswith(":\\"))
        for d in paths.drives():
            self.assertRegex(d, r"^[A-Z]:\\$")


class TextEncodingTest(unittest.TestCase):
    def test_files_written_by_windows_programs(self):
        tmp = tempfile.mkdtemp()
        text = "Title: Obsesión\nArtist: Aventura\n"
        for i, data in enumerate([text.encode("utf-8"), b"\xef\xbb\xbf" + text.encode("utf-8"),
                                  text.encode("utf-16"), text.encode("utf-16-le"), text.encode("cp1252")]):
            p = os.path.join(tmp, "%d.txt" % i)
            with open(p, "wb") as f:
                f.write(data)
            self.assertEqual(paths.read_text(p).replace("\r", ""), text, i)


class ItunesXmlTest(unittest.TestCase):
    def test_library_xml(self):
        from alpha_dj_bud.music_library import load_library_xml
        tmp = tempfile.mkdtemp()
        song = os.path.join(tmp, "Romeo Santos - Imitadora.mp3")
        open(song, "wb").close()
        lib = {
            "Tracks": {
                "101": {"Track ID": 101, "Name": "Imitadora", "Artist": "Romeo Santos", "BPM": 128,
                        "Comments": "8A - Energy 6", "Total Time": 215000, "Genre": "Bachata",
                        "Persistent ID": "0A1B2C3D4E5F6071", "Kind": "MPEG audio file",
                        "Location": paths.to_file_url(song)},
                "102": {"Track ID": 102, "Name": "A podcast", "Podcast": True,
                        "Persistent ID": "00000000000000FF"},
            },
            "Playlists": [
                {"Name": "Library", "Master": True, "Playlist Persistent ID": "1111"},
                {"Name": "Bachata", "Folder": True, "Playlist Persistent ID": "2222"},
                {"Name": "Sensual", "Playlist Persistent ID": "3333", "Parent Persistent ID": "2222",
                 "Playlist Items": [{"Track ID": 101}, {"Track ID": 102}]},
            ],
        }
        xml = os.path.join(tmp, "iTunes Music Library.xml")
        with open(xml, "wb") as f:
            plistlib.dump(lib, f)
        data = load_library_xml(xml)
        pid = int("0A1B2C3D4E5F6071", 16)
        self.assertEqual(list(data["tracks"]), [pid])
        t = data["tracks"][pid]
        self.assertEqual((t["title"], t["artist"], t["bpm"], t["duration"]), ("Imitadora", "Romeo Santos", 128.0, 215.0))
        self.assertEqual(paths.norm(t["path"]), paths.norm(song))
        names = {p["name"]: p for p in data["playlists"]}
        self.assertNotIn("Library", names)
        self.assertTrue(names["Bachata"]["folder"])
        self.assertEqual(names["Sensual"]["parent"], int("2222", 16))
        self.assertEqual(names["Sensual"]["items"], [pid])


if __name__ == "__main__":
    unittest.main()
