"""Recognise the same song in different files (downloaded twice, from other
sources, in other folders): 'Romeo Santos - Propuesta Indecente (Official
Video).mp3' and 'Propuesta Indecente' by 'Romeo Santos' are one song.

Two tracks are the same song when, after cleaning, the titles are equal and
the artists share a name (or one of the two has no artist). Remixes, versions,
live and acoustic takes stay different songs: their words are kept in the title.
"""
import re
import unicodedata

from . import artists

_BRACKETS = re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]")
_NOISE_WORDS = (r"official|oficial|music|video|videoclip|clip|audio|lyrics?|letra|visuali[sz]er|"
                r"hd|hq|4k|explicit|explicito|clean|mp3|320|kbps|\d{2,3}\s*kbps|free\s*download|"
                r"descarga|original\s*mix|extended|full|completo|completa|remaster(?:ed)?(?:\s*\d{4})?|"
                r"prod\.?.*|cover\s*art|\d{4}")
_NOISE_GROUP = re.compile(r"^\s*(?:(?:%s)[\s\-_.]*)+$" % _NOISE_WORDS, re.I)
_NOISE_TAIL = re.compile(r"(?:[\s\-_|]+(?:official|oficial)\s+(?:music\s+)?(?:video|audio|lyric\s+video)|"
                         r"[\s\-_|]+(?:video|audio)\s+(?:official|oficial)|"
                         r"[\s\-_|]+(?:lyrics?|letra)|[\s\-_|]+(?:hd|hq|4k))\s*$", re.I)
_FEAT = re.compile(r"\s*[\(\[]?\s*\b(?:feat\.?|ft\.?|featuring)\s+[^\)\]\-–—]*[\)\]]?", re.I)
_TRACK_NO = re.compile(r"^\s*(?:\d{1,3}\s*[-._)]\s*|\d{1,3}\s+(?=\D))")
_EXT = re.compile(r"\.(mp3|m4a|aac|wav|aiff?|flac|ogg|alac|mp4)$", re.I)
_DASH = re.compile(r"\s+[-–—|]\s+|\s*_-_\s*")


def _plain(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _clean_title(title):
    t = _EXT.sub("", (title or "").strip())
    t = _TRACK_NO.sub("", t)
    t = _BRACKETS.sub(lambda m: " " if _NOISE_GROUP.match(m.group(1)) or
                      re.match(r"\s*(feat\.?|ft\.?|featuring)\s", m.group(1), re.I) else m.group(0), t)
    t = _FEAT.sub(" ", t)
    for _ in range(3):
        t2 = _NOISE_TAIL.sub("", t)
        if t2 == t:
            break
        t = t2
    return t.strip()


def song_identity(title, artist):
    """(clean title, set of artists) of a track."""
    names = set(artists.artist_set(artist, title))
    t = _clean_title(title)
    parts = [p for p in _DASH.split(t) if p.strip()]
    if len(parts) >= 2:
        # 'Artist - Title' (or 'Title - Artist') written in the title
        art = [i for i, p in enumerate(parts) if names and artists.shares_artist(artists.artist_set(p), names)]
        if art:
            keep = [p for i, p in enumerate(parts) if i not in art]
            names |= set().union(*(artists.artist_set(parts[i]) for i in art))
        elif not names:
            names |= artists.artist_set(parts[0])
            keep = parts[1:]
        else:
            keep = parts                      # 'Title - Bachata Version' etc.
        t = " ".join(keep)
    return _plain(_clean_title(t)), frozenset(names)


def group_songs(tracks):
    """{track id: song id} for every track; copies of one song share the id
    (the id of the first copy)."""
    by_title = {}
    for tid, t in tracks.items():
        title, names = song_identity(getattr(t, "djay_title", None) or t.title,
                                     getattr(t, "djay_artist", None) or t.artist)
        if not title:
            continue
        by_title.setdefault(title, []).append((tid, names))
    song = {}
    for items in by_title.values():
        if len(items) == 1:
            continue
        groups = []                           # [(song id, all artist names)]
        for tid, names in items:
            for i, (gid, gnames) in enumerate(groups):
                if not names or not gnames or artists.shares_artist(set(names), set(gnames)):
                    song[tid] = gid
                    groups[i] = (gid, gnames | names)
                    break
            else:
                groups.append((tid, names))
                song[tid] = tid
    return song
