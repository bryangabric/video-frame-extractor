"""Frame extraction using FFmpeg."""

import os
import subprocess
import shutil
from pathlib import Path
from typing import Callable

# Hide console window when spawning FFmpeg/ExifTool on Windows
_CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _common_windows_paths() -> list[Path]:
    """Paths to check for FFmpeg/ExifTool on Windows."""
    paths = []
    if os.name == "nt":
        localappdata = Path(os.environ.get("LOCALAPPDATA", ""))
        base_dirs = [
            localappdata,
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
            Path.home(),
        ]
        for base in base_dirs:
            if not base.exists():
                continue
            for name in ("ffmpeg", "FFmpeg", "exiftool", "ExifTool"):
                for sub in (base / name, base / name / "bin"):
                    if sub.exists():
                        paths.append(sub)
        # Winget/ExifTool install to Local\Programs
        exiftool_programs = localappdata / "Programs" / "ExifTool"
        if exiftool_programs.exists():
            paths.append(exiftool_programs)
        # Winget FFmpeg (Gyan.FFmpeg) installs under WinGet\Packages\Gyan.FFmpeg_*\ffmpeg-*\bin
        winget_packages = localappdata / "Microsoft" / "WinGet" / "Packages"
        if winget_packages.exists():
            for pkg in winget_packages.iterdir():
                if pkg.is_dir() and "FFmpeg" in pkg.name:
                    for sub in pkg.iterdir():
                        bin_dir = sub / "bin" if sub.is_dir() else None
                        if bin_dir and bin_dir.exists():
                            paths.append(bin_dir)
                        elif sub.is_dir() and (sub / "ffmpeg.exe").exists():
                            paths.append(sub)
                    break
        if Path(r"C:\ffmpeg\bin").exists():
            paths.append(Path(r"C:\ffmpeg\bin"))
        if Path(r"C:\exiftool").exists():
            paths.append(Path(r"C:\exiftool"))
    return paths


def get_ffmpeg_path() -> str | None:
    """Find ffmpeg executable in PATH or common Windows locations."""
    p = shutil.which("ffmpeg")
    if p:
        return p
    for d in _common_windows_paths():
        exe = d / "ffmpeg.exe"
        if exe.exists():
            return str(exe)
    return None


def get_ffprobe_path() -> str | None:
    """Find ffprobe executable in PATH or common Windows locations."""
    p = shutil.which("ffprobe")
    if p:
        return p
    for d in _common_windows_paths():
        exe = d / "ffprobe.exe"
        if exe.exists():
            return str(exe)
    return None


def get_video_fps(video_path: str | Path) -> float:
    """
    Get the frame rate of a video using ffprobe.

    Returns:
        FPS as float, or 30.0 as fallback if detection fails.
    """
    ffprobe = get_ffprobe_path()
    if not ffprobe:
        return 30.0

    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=r_frame_rate",
                "-of", "csv=p=0",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
            creationflags=_CREATE_NO_WINDOW,
        )
        rate_str = result.stdout.strip()
        if rate_str and "/" in rate_str:
            num, den = map(int, rate_str.split("/"))
            return num / den if den else 30.0
    except (subprocess.SubprocessError, ValueError):
        pass
    return 30.0


def compute_frame_step(source_fps: float, target_fps: float) -> int:
    """
    Compute how many frames to skip (extract every Nth frame).

    Returns:
        Step value (e.g., 7 means extract every 7th frame).
    """
    if target_fps <= 0:
        return 1
    step = round(source_fps / target_fps)
    return max(1, step)


def extract_frames(
    video_path: str | Path,
    output_dir: str | Path,
    frame_step: int,
    quality: int = 2,
    cancelled: Callable[[], bool] | None = None,
    progress_callback: Callable[[int], None] | None = None,
) -> list[Path]:
    """
    Extract every Nth frame from a video to JPEG files.

    Args:
        video_path: Path to MP4 file.
        output_dir: Directory for output images.
        frame_step: Extract every Nth frame (e.g., 7 for every 7th).
        quality: FFmpeg JPEG quality (2-31, lower = better).
        cancelled: Optional callable returning True to abort.
        progress_callback: Optional callable(current_frame) for progress.

    Returns:
        List of paths to extracted image files.
    """
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg:
        raise RuntimeError("FFmpeg not found. Please install FFmpeg and add it to PATH.")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # FFmpeg select filter: not(mod(n, step)) keeps every step-th frame
    select_filter = f"select=not(mod(n\\,{frame_step}))"
    output_pattern = str(output_dir / "frame_%04d.jpg")

    cmd = [
        ffmpeg,
        "-i", str(video_path),
        "-vf", select_filter,
        "-vsync", "vfr",
        "-q:v", str(quality),
        "-y",  # Overwrite
        output_pattern,
    ]

    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=_CREATE_NO_WINDOW,
    )

    # Read stderr for progress (FFmpeg writes there)
    stderr_lines = []
    while True:
        if cancelled and cancelled():
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
            raise InterruptedError("Extraction cancelled")

        line = process.stderr.readline()
        if line:
            stderr_lines.append(line)
            # Parse frame= for progress (format: frame= 123)
            if "frame=" in line and progress_callback:
                try:
                    parts = line.split("frame=")
                    if len(parts) > 1:
                        frame_str = parts[1].strip().split()[0]
                        progress_callback(int(frame_str))
                except (ValueError, IndexError):
                    pass
        if line == "" and process.poll() is not None:
            break

    process.wait()
    if process.returncode != 0:
        raise RuntimeError(f"FFmpeg failed: {''.join(stderr_lines[-10:])}")

    return sorted(output_dir.glob("frame_*.jpg"))
