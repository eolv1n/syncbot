import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from app.matching.local_library import LocalLibrary, build_index
from app.models import SpotifyTrack


def make_track(artist, title):
    return SpotifyTrack('t', artist, title, datetime(2026, 12, 25, tzinfo=UTC))


class LocalLibraryTests(unittest.TestCase):
    def test_existing_base_version_and_different_remix(self):
        with TemporaryDirectory() as d:
            root=Path(d)/'audio';root.mkdir();(root/'Symbol - Yakuza (Extended Mix).aiff').write_bytes(b'test fixture')
            (root/'Alcatraz - Giv Me Luv (Sébastien Léger Remix).aiff').write_bytes(b'test fixture')
            output=Path(d)/'index.json'
            self.assertEqual(build_index(root,output),2)
            lib=LocalLibrary(output)
            self.assertIsNotNone(lib.find(make_track('Symbol','Yakuza')))
            self.assertIsNone(lib.find(make_track('Symbol','Some Other Track')))
            self.assertIsNone(lib.find(make_track('Alcatraz','Giv Me Luv (Jerome Isma-Ae Remix)')))

    def test_stale_index_not_used(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'index.json'
            p.write_text(json.dumps({'schema':1,'generated_at':(datetime.now(UTC)-timedelta(days=2)).isoformat(),'root':'/media','files':[{'artist':'Symbol','title':'Yakuza','path':'Yakuza.aiff'}]}))
            self.assertIsNone(LocalLibrary(p).find(make_track('Symbol','Yakuza')))

    def test_empty_or_unmounted_library_does_not_replace_index(self):
        with TemporaryDirectory() as d:
            root=Path(d)/'music';root.mkdir();p=Path(d)/'index.json';p.write_text('previous',encoding='utf-8')
            with self.assertRaises(ValueError):build_index(root,p)
            with self.assertRaises(ValueError):build_index(root,p,require_mount=True)
            self.assertEqual(p.read_text(),'previous')

    def test_different_short_artist_not_duplicate(self):
        with TemporaryDirectory() as d:
            root=Path(d)/'music';root.mkdir();(root/'TH;EM - Ciento (Original Mix).aiff').write_bytes(b'test fixture');p=Path(d)/'index.json';build_index(root,p)
            self.assertIsNone(LocalLibrary(p).find(make_track('TH;EN','Ciento')))

if __name__=='__main__':unittest.main()
