import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from app.config import AppSettings
from app.models import ActionType, MatchResult, SoundeoCandidate, SpotifyTrack, TrackStatus, WaitlistReason
from app.matching.normalizer import normalize_track
from app.services.runner import SyncRunner


def make_track(track_id: str, day: int) -> SpotifyTrack:
    return SpotifyTrack(
        spotify_track_id=track_id,
        artists_raw=f"Artist {track_id}",
        title_raw=f"Track {track_id}",
        added_at=datetime(2026, 1, day, tzinfo=UTC),
    )


class RunnerTests(unittest.TestCase):
    def _make_runner(self, tmpdir: str) -> tuple[AppSettings, SyncRunner]:
        with patch("app.services.runner.SpotifyClient"), patch("app.services.runner.SoundeoAutomation"):
            settings = AppSettings()
            settings.soundeo_voting_enabled = True
            settings.base_dir = Path(tmpdir)
            settings.data_dir = settings.base_dir / "data"
            settings.logs_dir = settings.base_dir / "logs"
            settings.artifacts_dir = settings.base_dir / "artifacts"
            settings.screenshots_dir = settings.artifacts_dir / "screenshots"
            settings.html_dir = settings.artifacts_dir / "html"
            settings.reports_dir = settings.artifacts_dir / "reports"
            settings.playwright_state_dir = settings.base_dir / "playwright" / ".auth"
            settings.sqlite_path = settings.data_dir / "app.db"
            settings.local_library_index_path = settings.data_dir / "local-library-index.json"
            settings.spotify_token_cache_path = settings.data_dir / "spotify_tokens.json"
            settings.data_dir.mkdir(parents=True, exist_ok=True)
            settings.reports_dir.mkdir(parents=True, exist_ok=True)
            runner = SyncRunner(settings)
        return settings, runner

    def test_daily_sync_processes_only_fresh_tracks(self) -> None:
        with TemporaryDirectory() as tmpdir:
            settings, runner = self._make_runner(tmpdir)

            fresh_track = make_track("fresh-track", 2)
            runner.repository.get_waitlist_tracks_due = MagicMock(return_value=["due-track"])
            runner.repository.set_state = MagicMock()
            runner.repository.export_summary = MagicMock(return_value=settings.reports_dir / "summary.json")
            runner.soundeo.close = MagicMock()
            runner._refresh_recent_downloads_cache = MagicMock(return_value=0)  # type: ignore[method-assign]
            runner.spotify.get_liked_tracks = MagicMock(return_value=[fresh_track])
            runner._run_tracks = MagicMock()  # type: ignore[method-assign]
            runner._daily_after = MagicMock(return_value=datetime(2025, 12, 31, tzinfo=UTC))

            exit_code = runner.run("daily-sync")

            self.assertEqual(exit_code, 0)
            runner._refresh_recent_downloads_cache.assert_called_once()
            runner.repository.get_waitlist_tracks_due.assert_not_called()
            runner.spotify.get_liked_tracks.assert_called_once_with(after=datetime(2025, 12, 31, tzinfo=UTC))
            self.assertEqual(runner._run_tracks.call_args.args[0], [fresh_track])

    def test_fresh_sync_skips_waitlist_retry(self) -> None:
        with TemporaryDirectory() as tmpdir:
            settings, runner = self._make_runner(tmpdir)

            fresh_track = make_track("fresh-track", 2)
            runner.repository.get_waitlist_tracks_due = MagicMock(return_value=["due-track"])
            runner.repository.set_state = MagicMock()
            runner.repository.export_summary = MagicMock(return_value=settings.reports_dir / "summary.json")
            runner.soundeo.close = MagicMock()
            runner._refresh_recent_downloads_cache = MagicMock(return_value=0)  # type: ignore[method-assign]
            runner.spotify.get_liked_tracks = MagicMock(return_value=[fresh_track])
            runner._run_tracks = MagicMock()  # type: ignore[method-assign]
            runner._daily_after = MagicMock(return_value=datetime(2025, 12, 31, tzinfo=UTC))

            exit_code = runner.run("fresh-sync")

            self.assertEqual(exit_code, 0)
            runner.repository.get_waitlist_tracks_due.assert_not_called()
            runner.spotify.get_liked_tracks.assert_called_once_with(after=datetime(2025, 12, 31, tzinfo=UTC))
            self.assertEqual(runner._run_tracks.call_args.args[0], [fresh_track])

    def test_sync_track_ids_only_runs_requested_liked_tracks(self) -> None:
        with TemporaryDirectory() as tmpdir:
            settings, runner = self._make_runner(tmpdir)

            wanted = make_track("wanted-track", 1)
            other = make_track("other-track", 2)
            runner.repository.export_summary = MagicMock(return_value=settings.reports_dir / "summary.json")
            runner.soundeo.close = MagicMock()
            runner._refresh_recent_downloads_cache = MagicMock(return_value=0)  # type: ignore[method-assign]
            runner.spotify.get_liked_tracks = MagicMock(return_value=[wanted, other])
            runner._run_tracks = MagicMock()  # type: ignore[method-assign]

            exit_code = runner.run_track_ids({"wanted-track"})

            self.assertEqual(exit_code, 0)
            runner._run_tracks.assert_called_once()
            self.assertEqual(runner._run_tracks.call_args.args[0], [wanted])

    def test_downloads_preflight_upserts_first_downloads_page(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            candidate = SoundeoCandidate(
                soundeo_track_id="soundeo-downloaded",
                title="Track Name",
                artists="Artist Name",
                is_downloaded=True,
            )
            rows = [("soundeo-downloaded", "artist name track name", None)]

            runner.soundeo.refresh_recent_downloaded_cache = MagicMock(return_value=[candidate])
            runner.soundeo.to_download_cache_rows = MagicMock(return_value=rows)

            cached = runner._refresh_recent_downloads_cache()

            self.assertEqual(cached, 1)
            runner.soundeo.refresh_recent_downloaded_cache.assert_called_once_with()
            runner.soundeo.to_download_cache_rows.assert_called_once_with([candidate])
            self.assertTrue(runner.repository.is_soundeo_track_downloaded("soundeo-downloaded"))

    def test_full_downloads_cache_replaces_cache(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            candidate = SoundeoCandidate(
                soundeo_track_id="soundeo-downloaded",
                title="Track Name",
                artists="Artist Name",
                is_downloaded=True,
            )
            rows = [("soundeo-downloaded", "artist name track name", None)]
            summary = runner.run.__globals__["RunSummary"](mode="sync-downloads-cache")

            runner.soundeo.refresh_downloaded_cache = MagicMock(return_value=[candidate])
            runner.soundeo.to_download_cache_rows = MagicMock(return_value=rows)
            runner.repository.replace_downloads_cache = MagicMock(return_value=1)
            runner.repository.upsert_downloads_cache = MagicMock(return_value=1)

            runner._sync_downloads_cache(summary)

            runner.soundeo.refresh_downloaded_cache.assert_called_once_with(max_pages=None)
            runner.repository.replace_downloads_cache.assert_called_once_with(rows)
            runner.repository.upsert_downloads_cache.assert_not_called()
            self.assertEqual(summary.processed, 1)
            self.assertEqual(summary.downloaded_already, 1)

    def test_limited_downloads_cache_upserts_without_replacing_cache(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            candidate = SoundeoCandidate(
                soundeo_track_id="soundeo-downloaded",
                title="Track Name",
                artists="Artist Name",
                is_downloaded=True,
            )
            rows = [("soundeo-downloaded", "artist name track name", None)]
            summary = runner.run.__globals__["RunSummary"](mode="sync-downloads-cache")

            runner.soundeo.refresh_downloaded_cache = MagicMock(return_value=[candidate])
            runner.soundeo.to_download_cache_rows = MagicMock(return_value=rows)
            runner.repository.replace_downloads_cache = MagicMock(return_value=1)
            runner.repository.upsert_downloads_cache = MagicMock(return_value=1)

            runner._sync_downloads_cache(summary, max_pages=3)

            runner.soundeo.refresh_downloaded_cache.assert_called_once_with(max_pages=3)
            runner.repository.upsert_downloads_cache.assert_called_once_with(rows)
            runner.repository.replace_downloads_cache.assert_not_called()
            self.assertEqual(summary.processed, 1)
            self.assertEqual(summary.downloaded_already, 1)

    def test_like_limit_goes_to_waitlist_instead_of_error(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            track = make_track("limited-track", 1)
            normalized = normalize_track(track)
            summary = runner.run.__globals__["RunSummary"](mode="daily-sync")
            match = MatchResult(
                candidate=SoundeoCandidate(
                    soundeo_track_id="soundeo-1",
                    title=track.title_raw,
                    artists=track.artists_raw,
                    is_available=False,
                ),
                score=95.0,
                match_type="fuzzy_high",
            )

            runner.repository.is_track_downloaded = MagicMock(return_value=False)
            runner.repository.is_soundeo_track_downloaded = MagicMock(return_value=False)
            runner.repository.was_action_recorded = MagicMock(return_value=False)
            runner.repository.record_action = MagicMock()
            runner.repository.record_match = MagicMock()
            runner.repository.put_waitlist = MagicMock()
            runner.soundeo.search_track = MagicMock(return_value=[match.candidate])
            runner.soundeo.apply_action = MagicMock(return_value=TrackStatus.LIKE_LIMIT_REACHED)

            runner._process_track(track, normalized, summary)

            self.assertEqual(summary.waitlisted, 1)
            self.assertEqual(summary.errors, 0)
            runner.repository.record_action.assert_called_once_with(
                track.spotify_track_id,
                ActionType.LIKE,
                TrackStatus.LIKE_LIMIT_REACHED.value,
            )

    def test_voting_disabled_waitlists_without_soundeo_action(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            runner.settings.soundeo_voting_enabled = False
            track = make_track("premium-track", 1)
            normalized = normalize_track(track)
            summary = runner.run.__globals__["RunSummary"](mode="fresh-sync")
            candidate = SoundeoCandidate(
                soundeo_track_id="soundeo-premium",
                title=track.title_raw,
                artists=track.artists_raw,
                is_available=False,
            )
            match = MatchResult(candidate=candidate, score=95.0, match_type="fuzzy_high")

            runner.repository.is_track_downloaded = MagicMock(return_value=False)
            runner.repository.is_soundeo_track_downloaded = MagicMock(return_value=False)
            runner.repository.record_action = MagicMock()
            runner.repository.record_match = MagicMock()
            runner.repository.put_waitlist = MagicMock()
            runner.soundeo.search_track = MagicMock(return_value=[candidate])
            runner.soundeo.apply_action = MagicMock()

            runner._process_track(track, normalized, summary)

            self.assertEqual(summary.waitlisted, 1)
            runner.soundeo.apply_action.assert_not_called()
            runner.repository.record_action.assert_called_once_with(
                track.spotify_track_id,
                ActionType.LIKE,
                TrackStatus.PREMIUM_REQUIRED.value,
            )
            match_args = runner.repository.record_match.call_args.args
            self.assertEqual(match_args[0], track.spotify_track_id)
            self.assertIsNotNone(match_args[1].candidate)
            self.assertEqual(match_args[1].candidate.soundeo_track_id, candidate.soundeo_track_id)
            self.assertEqual(match_args[2], TrackStatus.PREMIUM_REQUIRED)

    def test_premium_required_like_can_be_retried_when_voting_is_enabled(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            track = make_track("retry-like-track", 1)
            normalized = normalize_track(track)
            summary = runner.run.__globals__["RunSummary"](mode="sync-track-ids")
            candidate = SoundeoCandidate(
                soundeo_track_id="soundeo-retry-like",
                title=track.title_raw,
                artists=track.artists_raw,
                is_available=False,
            )

            runner.repository.upsert_spotify_track(track, normalized)
            runner.repository.record_action(track.spotify_track_id, ActionType.LIKE, TrackStatus.PREMIUM_REQUIRED.value)
            runner.soundeo.search_track = MagicMock(return_value=[candidate])
            runner.soundeo.apply_action = MagicMock(return_value=TrackStatus.LIKED_WAITING_AVAILABILITY)

            runner._process_track(track, normalized, summary)

            self.assertEqual(summary.liked, 1)
            runner.soundeo.apply_action.assert_called_once()
            self.assertTrue(runner.repository.was_successful_like_recorded(track.spotify_track_id))

    def test_empty_search_does_not_degrade_previous_star_to_waitlist(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            track = make_track("previously-starred", 1)
            normalized = normalize_track(track)
            summary = runner.run.__globals__["RunSummary"](mode="daily-sync")

            runner.repository.upsert_spotify_track(track, normalized)
            runner.repository.record_action(track.spotify_track_id, ActionType.STAR, TrackStatus.STARRED.value)
            runner.repository.put_waitlist(track.spotify_track_id, WaitlistReason.NOT_FOUND, 1)
            runner.soundeo.search_track = MagicMock(return_value=[])

            runner._process_track(track, normalized, summary)

            self.assertEqual(summary.starred, 1)
            self.assertEqual(summary.waitlisted, 0)
            self.assertEqual(runner.repository.waitlist_report(), [])
            actions = []
            with runner.repository.connection() as conn:
                actions = [
                    dict(row)
                    for row in conn.execute(
                        """
                        SELECT action_type, action_result, notes
                        FROM actions
                        WHERE spotify_track_id = ?
                        ORDER BY id
                        """,
                        (track.spotify_track_id,),
                    )
                ]
            self.assertEqual(actions[-1]["action_type"], ActionType.SKIP.value)
            self.assertEqual(actions[-1]["action_result"], TrackStatus.STARRED.value)
            self.assertIn("preserved previous successful status", actions[-1]["notes"])

    def test_problem_tracks_are_human_readable(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            track = SpotifyTrack(
                spotify_track_id="spotify-123",
                artists_raw="Artist Name",
                title_raw="Track Name",
                added_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
            summary = runner.run.__globals__["RunSummary"](mode="daily-sync")
            runner.repository.upsert_spotify_track = MagicMock(return_value=False)
            runner._process_track = MagicMock(side_effect=RuntimeError("boom"))  # type: ignore[method-assign]

            runner._run_tracks([track], summary)

            self.assertEqual(summary.errors, 1)
            self.assertEqual(summary.problem_tracks, ["Artist Name - Track Name [spotify-123]: boom"])

    def test_manual_review_waitlist_is_excluded_from_due_retry(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            old_track = SpotifyTrack(
                spotify_track_id="old-track",
                artists_raw="Old Artist",
                title_raw="Old Track",
                added_at=datetime.now(UTC) - timedelta(days=500),
            )
            runner.repository.upsert_spotify_track(old_track, normalize_track(old_track))
            runner.repository.put_waitlist(old_track.spotify_track_id, WaitlistReason.NOT_FOUND, 1)

            changed = runner.repository.mark_old_waitlist_for_manual_review(365, "test_old_waitlist")

            self.assertEqual(changed, 1)
            self.assertEqual(runner.repository.get_waitlist_tracks_due(), [])
            report = runner.repository.waitlist_report(older_than_days=365, status="manual_review")
            self.assertEqual(len(report), 1)
            self.assertEqual(report[0]["spotify_track_id"], "old-track")

    def test_manual_review_age_uses_release_date_before_added_at(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            old_release_recent_like = SpotifyTrack(
                spotify_track_id="old-release-recent-like",
                artists_raw="Old Release",
                title_raw="Recent Like",
                added_at=datetime.now(UTC),
                release_date="2025-01-10",
            )
            fresh_release_old_like = SpotifyTrack(
                spotify_track_id="fresh-release-old-like",
                artists_raw="Fresh Release",
                title_raw="Old Like",
                added_at=datetime.now(UTC) - timedelta(days=500),
                release_date=datetime.now(UTC).date().isoformat(),
            )
            for track in (old_release_recent_like, fresh_release_old_like):
                runner.repository.upsert_spotify_track(track, normalize_track(track))
                runner.repository.put_waitlist(track.spotify_track_id, WaitlistReason.NOT_FOUND, 1)

            changed = runner.repository.mark_old_waitlist_for_manual_review(120, "test_release_date_age")

            self.assertEqual(changed, 1)
            report = runner.repository.waitlist_report(status="manual_review")
            self.assertEqual(len(report), 1)
            self.assertEqual(report[0]["spotify_track_id"], old_release_recent_like.spotify_track_id)
            active = runner.repository.waitlist_report(status="active")
            self.assertEqual(len(active), 1)
            self.assertEqual(active[0]["spotify_track_id"], fresh_release_old_like.spotify_track_id)

    def test_refresh_spotify_metadata_does_not_touch_soundeo(self) -> None:
        with TemporaryDirectory() as tmpdir:
            settings, runner = self._make_runner(tmpdir)
            track = SpotifyTrack(
                spotify_track_id="metadata-track",
                artists_raw="Artist Name",
                title_raw="Track Name",
                added_at=datetime(2026, 1, 1, tzinfo=UTC),
                release_date="2024-01-01",
            )
            runner.spotify.get_liked_tracks = MagicMock(return_value=[track])
            runner.soundeo.refresh_recent_downloaded_cache = MagicMock()
            runner.repository.export_summary = MagicMock(return_value=settings.reports_dir / "summary.json")
            runner.soundeo.close = MagicMock()

            exit_code = runner.run("refresh-spotify-metadata")

            self.assertEqual(exit_code, 0)
            runner.spotify.get_liked_tracks.assert_called_once_with()
            runner.soundeo.refresh_recent_downloaded_cache.assert_not_called()
            report = runner.repository.waitlist_report()
            self.assertEqual(report, [])

    def test_added_at_cleanup_keeps_recent_like_even_if_release_old(self):
        with TemporaryDirectory() as tmpdir:
            _, runner=self._make_runner(tmpdir)
            now=datetime.now(UTC)
            recent=SpotifyTrack("recent", "Artist", "Recent Like", now, release_date="1990-01-01")
            old=SpotifyTrack("old", "Artist", "Old Like", now-timedelta(days=40), release_date=now.date().isoformat())
            for t in (recent,old):
                runner.repository.upsert_spotify_track(t,normalize_track(t))
                runner.repository.put_waitlist(t.spotify_track_id,WaitlistReason.NOT_FOUND,1)
            self.assertEqual(runner.repository.mark_old_waitlist_for_manual_review(30,"added",age_basis="added_at",checked_since=(now-timedelta(minutes=1)).isoformat()),1)
            self.assertEqual([x["spotify_track_id"] for x in runner.repository.waitlist_report(status="active")],["recent"])

    def test_previous_vote_refreshes_retry_without_duplicate_vote(self):
        with TemporaryDirectory() as tmpdir:
            _, runner=self._make_runner(tmpdir)
            t=make_track("voted",1); summary=runner.run.__globals__["RunSummary"](mode="sync-track-ids")
            runner.repository.upsert_spotify_track(t,normalize_track(t))
            runner.repository.record_action(t.spotify_track_id,ActionType.LIKE,TrackStatus.LIKED_WAITING_AVAILABILITY.value)
            runner.repository.put_waitlist(t.spotify_track_id,WaitlistReason.NOT_AVAILABLE_YET,1)
            runner.soundeo.search_track.return_value=[SoundeoCandidate("exact",t.title_raw,t.artists_raw,is_available=False)]
            runner._process_track(t,normalize_track(t),summary)
            runner.soundeo.apply_action.assert_not_called()
            self.assertEqual(summary.waitlisted,1)
            self.assertEqual(runner.repository.waitlist_report()[0]["retry_count"],1)

    def test_skip_existing_local_file_never_stars(self):
        with TemporaryDirectory() as tmpdir:
            _,runner=self._make_runner(tmpdir)
            t=make_track("local",1);summary=runner.run.__globals__["RunSummary"](mode="fresh-sync")
            runner.local_library.find=MagicMock(return_value={"path":"Music/track.aiff"})
            runner.repository.upsert_spotify_track(t,normalize_track(t))
            runner.repository.put_waitlist(t.spotify_track_id,WaitlistReason.NOT_FOUND,1)
            runner._process_track(t,normalize_track(t),summary)
            self.assertEqual(summary.local_library_already,1)
            runner.soundeo.search_track.assert_not_called();runner.soundeo.apply_action.assert_not_called()
            self.assertEqual(runner.repository.waitlist_report(),[])

    def test_failed_track_does_not_advance_cursor(self):
        with TemporaryDirectory() as tmpdir:
            _,runner=self._make_runner(tmpdir)
            runner.repository.set_state=MagicMock();runner.repository.export_summary=MagicMock(return_value=Path(tmpdir)/"summary.json")
            runner.soundeo.refresh_recent_downloaded_cache=MagicMock(return_value=[]);runner.soundeo.to_download_cache_rows=MagicMock(return_value=[])
            runner.spotify.get_liked_tracks=MagicMock(return_value=[make_track("failed",1)])
            def error(tracks,summary):summary.errors=1
            runner._run_tracks=MagicMock(side_effect=error)
            runner.run("fresh-sync")
            runner.repository.set_state.assert_not_called()

    def test_waitlist_report_includes_last_soundeo_release_metadata(self) -> None:
        with TemporaryDirectory() as tmpdir:
            _, runner = self._make_runner(tmpdir)
            track = make_track("waitlisted-track", 1)
            match = MatchResult(
                candidate=SoundeoCandidate(
                    soundeo_track_id="soundeo-1",
                    title="Track waitlisted-track",
                    artists="Artist waitlisted-track",
                    release_name="Original Release",
                    release_date="2025-03-14",
                ),
                score=91.0,
                match_type="fuzzy_high",
            )
            runner.repository.upsert_spotify_track(track, normalize_track(track))
            runner.repository.record_match(track.spotify_track_id, match, TrackStatus.LIKED_WAITING_AVAILABILITY)
            runner.repository.put_waitlist(track.spotify_track_id, WaitlistReason.NOT_AVAILABLE_YET, 1)

            report = runner.repository.waitlist_report()

            self.assertEqual(report[0]["last_match_release_name"], "Original Release")
            self.assertEqual(report[0]["last_match_release_date"], "2025-03-14")


if __name__ == "__main__":
    unittest.main()
