import json
from datetime import UTC, datetime
from pathlib import Path
import unittest
from app.models import SpotifyTrack, SoundeoCandidate
from app.matching.matcher import pick_best_match, candidate_rejections
from app.integrations.soundeo import SoundeoAutomation
from app.config import AppSettings
from app.matching.normalizer import normalize_track

DATA = json.loads((Path(__file__).parent / 'fixtures' / 'release_audit_20261225.json').read_text(encoding='utf-8'))

def track(row):
    return SpotifyTrack(row['id'], row['artist'], row['title'], datetime(2026, 12, 25, tzinfo=UTC), release_date=row['release_date'])

class ReleaseAuditTests(unittest.TestCase):
    def test_all_verified_releases_are_matchable_by_metadata(self):
        self.assertEqual(len(DATA), 29)
        self.assertEqual(sum(r['catalog'] is not None for r in DATA), 23)
        for row in DATA:
            with self.subTest(track=row['title']):
                t=track(row)
                if row['catalog'] is None:
                    self.assertEqual(pick_best_match(t, []).match_type, 'no_candidates')
                    continue
                artist,title,date=row['catalog']
                c=SoundeoCandidate('fixture', title, artist, release_date=date, is_available=True)
                self.assertEqual(pick_best_match(t,[c]).candidate,c, candidate_rejections(t,c))

    def test_short_artist_different_alias_is_rejected(self):
        t=track(DATA[18]);wrong=SoundeoCandidate('wrong','Ciento','TH;EM',release_date='2026-08-07',is_available=True)
        self.assertIn('artist',candidate_rejections(t,wrong))
        self.assertIsNone(pick_best_match(t,[wrong]).candidate)

    def test_verified_date_cannot_be_applied_to_unrelated_id(self):
        t=track(DATA[23]);t.spotify_track_id='other-id'; c=SoundeoCandidate('old','Sapphire','John Grand',release_date='2024-05-03',is_available=True)
        self.assertIn('release_year',candidate_rejections(t,c))
        self.assertIsNone(pick_best_match(t,[c]).candidate)

    def test_date_override_does_not_accept_other_title(self):
        t=track(DATA[23]);c=SoundeoCandidate('different','Sapphire Sky','John Grand',release_date='2024-05-03',is_available=True)
        self.assertIsNone(pick_best_match(t,[c]).candidate)

    def test_sapphire_verified_dj_version_and_unrelated_variant(self):
        t=track(DATA[23])
        old=SoundeoCandidate('18137910','Sapphire (DJ Version)','John Grand',release_date='2024-05-03',is_available=True,extra_labels=['John Grand - Sapphire (DJ Version) 7:56','dj version','Euphonic'])
        album=SoundeoCandidate('21186982','Sapphire (DJ Version)','John Grand',release_date='2026-01-08',is_available=False)
        self.assertEqual(pick_best_match(t,[album,old]).candidate,old)
        conflicting=SoundeoCandidate('conflict','Sapphire (DJ Version)','John Grand',release_date='2024-05-03',is_available=True,extra_labels=['DJ Version','Another Artist Remix'])
        self.assertIsNone(pick_best_match(t,[conflicting]).candidate)
        wrong=SoundeoCandidate('wrong','Sapphire (John Grand Remix)','John Grand',release_date='2024-05-03',is_available=True)
        self.assertIsNone(pick_best_match(t,[wrong]).candidate)
        t.spotify_track_id='other-id'
        self.assertIsNone(pick_best_match(t,[old]).candidate)

    def test_el_cuerpo_decide_never_substitute_original(self):
        t=track(DATA[26])
        wrong=SoundeoCandidate('22455005','El Cuerpo Decide (Original Mix)','Stefano Mapo',release_date='2026-06-12',is_available=True)
        self.assertIn('variant',candidate_rejections(t,wrong))
        self.assertIsNone(pick_best_match(t,[wrong]).candidate)

    def test_remixer_with_shared_name_wrong_version_is_rejected(self):
        t=SpotifyTrack('test','Hernan Cattaneo, Cass (UK), Framewerk',"Dum Dums - Framewerk's Ambient Chronicles Remix",datetime(2026,12,25,tzinfo=UTC)); c=SoundeoCandidate('wrong','Dum Dums (Framewerk Remix)','Hernan Cattaneo, Cass (UK)',is_available=True)
        self.assertIn('variant',candidate_rejections(t,c))
        self.assertIsNone(pick_best_match(t,[c]).candidate)

    def test_never_substitute_alcatraz_other_remixer(self):
        t=track(DATA[3]);c=SoundeoCandidate('wrong','Giv Me Luv (Sébastien Léger Remix)','Alcatraz',release_date='2026-02-27',is_available=True)
        self.assertIsNone(pick_best_match(t,[c]).candidate)

    def test_till_tonight_ferry_fix_not_base(self):
        t=track(DATA[11]);c=SoundeoCandidate('wrong','Till Tonight (Ferry Corsten Fix)','Laidback Luke, Jonathan Mendelsohn',release_date='2010-08-09',is_available=True)
        self.assertIsNone(pick_best_match(t,[c]).candidate)

    def test_catalogue_alias_is_prioritized_in_queries(self):
        a=SoundeoAutomation(AppSettings());q=a._search_queries(normalize_track(track(DATA[3])))
        self.assertIn('giv me luv',q[0]);self.assertTrue(any('give me luv' in x.casefold() for x in q))

if __name__ == '__main__': unittest.main()
