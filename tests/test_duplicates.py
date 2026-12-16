"""Copies of one song in different files count as one track."""
import time
import unittest

from alpha_dj_bud import recommender
from alpha_dj_bud.duplicates import group_songs, song_identity
from alpha_dj_bud.library_base import Track


class IdentityTest(unittest.TestCase):
    def same(self, a, b):
        self.assertEqual(song_identity(*a)[0], song_identity(*b)[0], (a, b))

    def different(self, a, b):
        self.assertNotEqual(song_identity(*a)[0], song_identity(*b)[0], (a, b))

    def test_names(self):
        base = ("Propuesta Indecente", "Romeo Santos")
        self.same(base, ("Romeo Santos - Propuesta Indecente (Official Video)", ""))
        self.same(base, ("01 - Romeo Santos - Propuesta Indecente [HD].mp3", ""))
        self.same(base, ("Propuesta Indecente - Romeo Santos", "Romeo Santos"))
        self.same(base, ("Propuesta Indecente (Official Music Video)", "Romeo Santos"))
        self.same(base, ("PROPUESTA INDECENTE", "romeo santos"))
        self.same(("Obsesión", "Aventura"), ("Obsesion (Video Oficial)", "Aventura ft. Judy Santos"))
        self.same(("Bachata Rosa", "Juan Luis Guerra"), ("Bachata Rosa (Remastered 2019)", "Juan Luis Guerra"))
        self.different(base, ("Propuesta Indecente (DJ Tronky Remix)", "Romeo Santos"))
        self.different(("Amantes", "EKA"), ("Amantes - Bachata Version", "EKA"))


def lib():
    t = [
        Track("cur", "Now", "DJ Now", 128.0, "3A", 200),
        Track("a1", "Propuesta Indecente", "Romeo Santos", 128.0, "3A", 200),
        Track("a2", "Romeo Santos - Propuesta Indecente (Official Video)", "", 128.5, "3A", 201),
        Track("a3", "Propuesta Indecente", "Other Singer", 128.0, "3A", 200),   # a cover: another song
        Track("b1", "Darte un Beso", "Prince Royce", 129.0, "3B", 200),
        Track("b2", "Darte un Beso [HQ]", "Prince Royce", 129.0, "3B", 200),
        Track("c1", "Obsesion", "Aventura", 127.0, "2A", 200),
    ]

    class Lib:
        tracks = {x.id: x for x in t}
        song_of = group_songs(tracks)

        def get(self, tid):
            return self.tracks.get(tid)
    return Lib()


class RecommendTest(unittest.TestCase):
    def ids(self, l, played=(), **opts):
        cur = l.get("cur")
        o = {"limit": 10, "variety": 0, "artistWindow": 0}
        o.update(opts)
        return [x["id"] for x in recommender.recommend(l, cur, list(l.tracks), list(played), None, "bachata", o)[0]]

    def test_groups(self):
        l = lib()
        self.assertEqual(l.song_of["a1"], l.song_of["a2"])
        self.assertNotEqual(l.song_of.get("a3"), l.song_of["a1"])
        self.assertEqual(l.song_of["b1"], l.song_of["b2"])
        self.assertNotIn("c1", l.song_of)

    def test_one_copy_in_the_list(self):
        got = self.ids(lib())
        self.assertEqual(len({"a1", "a2"} & set(got)), 1)
        self.assertEqual(len({"b1", "b2"} & set(got)), 1)
        self.assertIn("a3", got)                         # same title, other artist: kept

    def test_played_copy_is_not_suggested(self):
        got = self.ids(lib(), played=["a2", "b1"])
        self.assertFalse({"a1", "a2", "b1", "b2"} & set(got))
        self.assertIn("c1", got)

    def test_option_off(self):
        got = self.ids(lib(), played=["a2"], dedupeSongs=False)
        self.assertIn("a1", got)
        self.assertIn("b1", got)
        self.assertIn("b2", got)

    def test_big_library_is_fast(self):
        tracks = {"t%d" % i: Track("t%d" % i, "Song %d (Official Video)" % (i % 9000),
                                   "Artist %d" % (i % 9000), 128.0, "3A", 200) for i in range(15000)}
        t = time.time()
        groups = group_songs(tracks)
        self.assertLess(time.time() - t, 5)
        self.assertEqual(groups["t0"], groups["t9000"])


if __name__ == "__main__":
    unittest.main()
