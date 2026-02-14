"""Recursively scan for MP4 video files."""

import os
from pathlib import Path


def find_mp4_files(root_dir: str | Path) -> list[Path]:
    """
    Recursively find all MP4 files in the given directory.

    Args:
        root_dir: Root directory to search.

    Returns:
        List of paths to MP4 files, sorted for consistent ordering.
    """
    root = Path(root_dir).resolve()
    if not root.is_dir():
        return []

    mp4_files = []
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() == ".mp4":
            mp4_files.append(path)

    return sorted(mp4_files)
