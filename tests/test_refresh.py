"""The ⟳ button: other suitable tracks come up, then the oldest come back."""
import os
import tempfile
import time
import unittest

from alpha_dj_bud import recommender
from alpha_dj_bud.library_base import Track


class Lib:
    def __init__(self, tracks):
        self.tracks = {t.id: t for t in tracks}

    def get(self, tid):
        return self.tracks.get(tid)


def library(n=30):
    cur = Track("cur", "Now", "DJ Now", 128.0, "3A", 200)
    ts = [Track("t%02d" % i, "Song %d" % i, "Artist %d" % i, 126.0 + (i % 5), ("3A", "3B", "2A", "4A")[i % 4], 200)
          for i in range(n)]
    return cur, Lib([cur] + ts)


OPTS = {"limit": 5, "variety": 0}


class RecommendRotationTest(unittest.TestCase):
    def test_rotated_tracks_go_after_the_others(self):
        cur, lib = library()
        pool = list(lib.tracks)
        first, _ = recommender.recommend(lib, cur, pool, [], None, "bachata", OPTS)
        ids1 = [x["id"] for x in first]
        second, _ = recommender.recommend(lib, cur, pool, [], None, "bachata", OPTS,
                                          rotated={t: 1 for t in ids1})
        ids2 = [x["id"] for x in second]
        self.assertEqual(len(ids2), 5)
        self.assertFalse(set(ids1) & set(ids2))
        self.assertTrue(all("_rot" not in x for x in second))

    def test_few_tracks_oldest_rotation_comes_back_first(self):
        cur, lib = library(6)
        pool = list(lib.tracks)
        a = [x["id"] for x in recommender.recommend(lib, cur, pool, [], None, "bachata", OPTS)[0]]
        rot = {t: 1 for t in a}
        b = [x["id"] for x in recommender.recommend(lib, cur, pool, [], None, "bachata", OPTS, rotated=rot)[0]]
        rot.update({t: 2 for t in b})
        c = [x["id"] for x in recommender.recommend(lib, cur, pool, [], None, "bachata", OPTS, rotated=rot)[0]]
        self.assertNotEqual(set(a), set(b))
        self.assertEqual(c[0], [t for t in c if rot.get(t) == 1][0])   # round-1 tracks lead again


class AppRefreshTest(unittest.TestCase):
    def setUp(self):
        from tests import fixture
        tmp = tempfile.mkdtemp()
        os.environ["ALPHA_DJ_BUD_HOME"] = os.path.join(tmp, "home")
        db = fixture.build(os.path.join(tmp, "MediaLibrary.db"))
        from alpha_dj_bud.server import AppState
        self.st = AppState(db)
        self.st.action("playlist", {"id": "djay:all"})
        self.st.action("current", {"id": "t01"})

    def ids(self):
        return [x["id"] for x in self.st.snapshot()["suggestions"]]

    def test_button_changes_and_resets(self):
        st = self.st
        before = self.ids()
        self.assertTrue(before)
        st.action("refresh", {})
        after = self.ids()
        # every suitable track was already on screen: the same ones come back
        self.assertEqual(set(before), set(after))
        self.assertEqual(set(before), set(st.rotation_levels()))
        # still pushed down after the track changes
        st.action("current", {"id": after[0]})
        self.assertTrue(set(st.rotation_levels()))
        # expires after 30 minutes
        for v in st.rotated.values():
            v[1] = time.time() - 31 * 60
        self.assertEqual(st.rotation_levels(), {})
        st.action("refresh", {})
        st.new_set()
        self.assertEqual(st.rotation_levels(), {})


if __name__ == "__main__":
    unittest.main()
