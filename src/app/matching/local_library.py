"""Read-only inventory of user-supplied audio already accessible locally.

The index is produced on the computer with the mounted library. It contains only
names and paths of existing nonempty files, never audio or credentials. A stale,
missing or empty inventory is not evidence that a file is absent.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from dataclasses import replace
from app.matching.normalizer import normalize_track
from app.matching.matcher import _variant_gate
from app.matching.release_evidence import catalog_track, catalog_candidate
from app.models import SpotifyTrack, SoundeoCandidate

LOGGER = logging.getLogger(__name__)
AUDIO = {".aiff", ".aif", ".flac", ".wav", ".mp3", ".m4a"}


def build_index(root: Path, output: Path, require_mount: bool = False) -> int:
    root = root.resolve(strict=True)
    if not root.is_dir() or (require_mount and not os.path.ismount(root)):
        raise ValueError(f"Library unavailable or not mounted: {root}")
    files = []
    for path in root.rglob("*"):
        if path.suffix.casefold() not in AUDIO or path.is_symlink() or not path.is_file():
            continue
        if path.stat().st_size <= 0 or " - " not in path.stem:
            continue
        artist, title = path.stem.split(" - ", 1)
        if artist.strip() and title.strip():
            files.append({"artist": artist, "title": title, "path": str(path.relative_to(root))})
    if not files:
        raise ValueError("No valid files; refusing to replace previous local index")
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_name(output.name + ".tmp")
    temp.write_text(json.dumps({"schema": 1, "generated_at": datetime.now(UTC).isoformat(), "root": str(root), "files": files}, ensure_ascii=False), encoding="utf-8")
    temp.replace(output)
    return len(files)


class LocalLibrary:
    def __init__(self, path: Path, max_age_hours: int = 24):
        self.root = None
        self.files = []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            stamp = datetime.fromisoformat(data["generated_at"])
            age = datetime.now(UTC) - stamp
            if data.get("schema") != 1 or age < timedelta(minutes=-5) or age > timedelta(hours=max_age_hours):
                raise ValueError("stale or invalid local library snapshot")
            root, files = data["root"], data["files"]
            if not isinstance(root, str) or not root or not isinstance(files, list) or not files:
                raise ValueError("empty or invalid local library snapshot")
            for i, f in enumerate(files):
                if not all(isinstance(f.get(k), str) and f[k] for k in ("artist", "title", "path")):
                    raise ValueError("invalid local library row")
            self.root, self.files = root, files
        except (OSError, ValueError, TypeError, KeyError) as exc:
            LOGGER.info("Local library index unavailable: %s", exc)

    def find(self, source: SpotifyTrack) -> dict[str, str] | None:
        track = catalog_track(source)
        n = normalize_track(track)
        tokens = lambda x: set(x.split()) - {"and"}
        for row in self.files:
            c = catalog_candidate(source, SoundeoCandidate("local", row["title"], row["artist"]))
            cn = normalize_track(replace(track, artists_raw=c.artists, title_raw=c.title))
            if tokens(n.artist) == tokens(cn.artist) and n.title == cn.title and _variant_gate(n.remix, c):
                return row
        return None
