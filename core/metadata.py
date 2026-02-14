"""Copy EXIF/metadata from video to extracted images using ExifTool."""

import csv
import os
import subprocess
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from .extractor import get_video_fps, _common_windows_paths

# Hide console window when spawning ExifTool on Windows
_CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

# Timeout for batch operations (many files); 120s for large videos
BATCH_TIMEOUT = 120


def get_exiftool_path() -> str | None:
    """Find exiftool executable in PATH or common Windows locations."""
    p = shutil.which("exiftool")
    if p:
        return p
    for d in _common_windows_paths():
        for name in ("exiftool.exe", "exiftool(-k).exe"):
            exe = d / name
            if exe.exists():
                return str(exe)
    return None


def _get_video_creation_date(exiftool: str, video_path: Path) -> datetime:
    """Get creation/modification date from video for use as timestamp base."""
    for tag in ("CreateDate", "DateTimeOriginal", "ModificationDate", "MediaCreateDate"):
        result = subprocess.run(
            [exiftool, "-d", "%Y:%m:%d %H:%M:%S", f"-{tag}", "-s3", str(video_path)],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=_CREATE_NO_WINDOW,
        )
        val = result.stdout.strip() if result.stdout else ""
        if val:
            try:
                return datetime.strptime(val, "%Y:%m:%d %H:%M:%S")
            except ValueError:
                continue
    return datetime.now()


def copy_metadata_to_images(
    video_path: str | Path,
    image_paths: list[Path],
    frame_step: int,
    copy_exif: bool = True,
    add_frame_timestamps: bool = True,
    cancelled: Callable[[], bool] | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> None:
    """
    Copy metadata from video to extracted images using batched ExifTool calls.
    Uses 1–2 ExifTool invocations per video instead of 2 per image.
    """
    exiftool = get_exiftool_path()
    if not exiftool:
        raise RuntimeError("ExifTool not found. Please install ExifTool and add it to PATH.")

    video_path = Path(video_path)
    total = len(image_paths)
    if not total:
        return

    fps = get_video_fps(video_path)
    base_dt = _get_video_creation_date(exiftool, video_path)

    # Batch 1: Copy all tags from video to all images (1 ExifTool call)
    if copy_exif and total > 0:
        if cancelled and cancelled():
            raise InterruptedError("Metadata copy cancelled")

        args = [exiftool, "-overwrite_original", "-q", "-TagsFromFile", str(video_path), "-All:All"]
        args.extend(str(p) for p in image_paths)

        subprocess.run(
            args,
            capture_output=True,
            check=True,
            timeout=BATCH_TIMEOUT,
            cwd=image_paths[0].parent,
            creationflags=_CREATE_NO_WINDOW,
        )

        if progress_callback:
            progress_callback(total // 2, total)

    # Batch 2: Set DateTimeOriginal per frame via CSV import (1 ExifTool call)
    if add_frame_timestamps and total > 0:
        if cancelled and cancelled():
            raise InterruptedError("Metadata copy cancelled")

        work_dir = image_paths[0].parent
        csv_path = None

        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, newline="", encoding="utf-8") as f:
                csv_path = f.name
                writer = csv.writer(f)
                writer.writerow(["SourceFile", "DateTimeOriginal"])
                for i, img_path in enumerate(image_paths):
                    try:
                        frame_num = int(img_path.stem.split("_")[-1])
                    except (ValueError, IndexError):
                        frame_num = i + 1
                    video_frame_index = 1 + (frame_num - 1) * frame_step
                    offset_sec = (video_frame_index - 1) / fps
                    frame_dt = base_dt + timedelta(seconds=offset_sec)
                    dt_str = frame_dt.strftime("%Y:%m:%d %H:%M:%S")
                    writer.writerow([img_path.name, dt_str])

            subprocess.run(
                [exiftool, "-overwrite_original", "-q", f"-csv={csv_path}", "."],
                capture_output=True,
                check=True,
                timeout=BATCH_TIMEOUT,
                cwd=str(work_dir),
                creationflags=_CREATE_NO_WINDOW,
            )
        finally:
            if csv_path and os.path.exists(csv_path):
                os.unlink(csv_path)

        if progress_callback:
            progress_callback(total, total)
