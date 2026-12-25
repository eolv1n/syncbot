"""Verified public release metadata, not audio nor a catalog availability claim.

Use a correction only for the exact Spotify ID *and* original metadata tuple.
The candidate still has to match the verified artist, title and version.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from app.matching.normalizer import extract_remix, normalize_text, normalize_track
from app.models import SpotifyTrack, SoundeoCandidate


@dataclass(frozen=True)
class ReleaseEvidence:
    source_artist: str
    source_title: str
    source_date: str | None
    artist: str
    title: str
    release_date: str | None
    source: str
    candidate_title_aliases: tuple[str, ...] = ()
    artist_aliases: tuple[str, ...] = ()


# Source releases were independently checked on 2026-12-25. This table is
# intentionally narrow: no title-only overrides and no widened date tolerance.
VERIFIED: dict[str, ReleaseEvidence] = {
    "16JMPzCnNHKY5CDgckZifG": ReleaseEvidence("TH;EN", "Ciento", "2026-08-07", "TH;EN", "Ciento", "2026-08-07", "https://www.beatport.com/release/ciento/7243484", artist_aliases=("THEN",)),
    "4vCg1Gd7HyVBHqdEtyE0Jz": ReleaseEvidence("Antrim, Gaspar Aguilera, Manu Pavez", "Dawn in Port - Gaspar Aguilera & Manu Pavez - Mixed", "2026-07-10", "Antrim", "Dawn in Port (Gaspar Aguilera & Manu Pavez Remix)", "2023-10-20", "https://www.beatport.com/track/dawn-in-port/18079489", candidate_title_aliases=("Dawn in Port (Gaspar Aguilera & Manu Pavez)", "Dawn in Port - Gaspar Aguilera & Manu Pavez")),
    "7yB0A3L7WvhCu6nKlYMMnc": ReleaseEvidence("John Grand", "Sapphire", "2026-01-08", "John Grand", "Sapphire", "2024-05-03", "https://www.beatport.com/release/sapphire/4533640", candidate_title_aliases=("Sapphire (DJ Version)",)),
    "635NHDtIeKGnYFeS6SnTbV": ReleaseEvidence("Taras Bazeev", "Jaunty", "2023-06-30", "Taras Bazeev", "Jaunty", "2019-05-26", "https://music.apple.com/us/song/1463202361"),
    "1YLSKQ9mQo6azsPEOLRZHI": ReleaseEvidence("Alcatraz, Jerome Isma-Ae", "Give me Luv - Jerome Isma-Ae Remix - Radio Edit", "2026-02-27", "Alcatraz", "Giv Me Luv (Jerome Isma-Ae Remix)", "2026-02-27", "https://music.apple.com/us/album/giv-me-luv-jerome-isma-ae-remix-single/1873950375", candidate_title_aliases=("Give Me Luv (Jerome Isma-Ae Remix)",)),
    "7cFzUxkBp7Jvpa0lPgdLMP": ReleaseEvidence("Durante, Emi Galvan, Jody Wisternoff, James Grant", "Lunar Circuit - Anjunadeep 16 Edit (Mixed)", "2026-02-20", "Durante, Emi Galvan", "Lunar Circuit", "2026-02-20", "https://www.beatport.com/track/lunar-circuit/28913524"),
}


def evidence_for(track: SpotifyTrack) -> ReleaseEvidence | None:
    evidence = VERIFIED.get(track.spotify_track_id)
    if evidence is None:
        return None
    if (normalize_text(track.artists_raw), normalize_text(track.title_raw), track.release_date) != (normalize_text(evidence.source_artist), normalize_text(evidence.source_title), evidence.source_date):
        return None
    return evidence


def catalog_track(track: SpotifyTrack) -> SpotifyTrack:
    evidence = evidence_for(track)
    if evidence is None:
        return track
    return replace(track, artists_raw=evidence.artist, title_raw=evidence.title, release_date=evidence.release_date)


def catalog_candidate(track: SpotifyTrack, candidate: SoundeoCandidate) -> SoundeoCandidate:
    evidence = evidence_for(track)
    if evidence is None:
        return candidate
    artist = candidate.artists
    title = candidate.title
    if normalize_text(artist) in {normalize_text(a) for a in evidence.artist_aliases}:
        artist = evidence.artist
    # Alias is scoped to the exact release artist, not another same-name song.
    labels = candidate.extra_labels
    if normalize_text(artist) == normalize_text(evidence.artist) and normalize_text(title) in {normalize_text(t) for t in evidence.candidate_title_aliases}:
        # The catalog often repeats the display title/variant on another line.
        # Remove only its exact verified alias, not unrelated variant evidence.
        alias = normalize_text(title)
        variant = normalize_text(extract_remix(title) or "")
        duplicates = {alias, normalize_text(f"{artist} {title}")}
        if variant:
            duplicates.add(variant)
        # Soundeo appends the duration to the title in its row text.
        labels = [label for label in labels if normalize_text(re.sub(r"\s+\d{1,2}:\d{2}(?::\d{2})?$", "", label.strip())) not in duplicates]
        title = evidence.title
    return replace(candidate, artists=artist, title=title, extra_labels=labels)


def verified_identity_gate(track: SpotifyTrack, candidate: SoundeoCandidate) -> bool:
    """For a date/credit correction, require exact canonical core identity."""
    if evidence_for(track) is None:
        return True
    canon = catalog_track(track)
    cand = catalog_candidate(track, candidate)
    t = normalize_track(canon)
    c = normalize_track(replace(canon, artists_raw=cand.artists, title_raw=cand.title))
    # Artist order is unimportant, but extra unrelated artists aren't an alias.
    tokens = lambda x: set(x.split()) - {"and"}
    return tokens(t.artist) == tokens(c.artist) and t.title == c.title
