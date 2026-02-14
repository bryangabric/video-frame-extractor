# Video Frame Extractor

Extract frames from MP4 videos at a custom frame rate, with EXIF metadata (GPS, timestamps) copied from the source video.

## Features

- **Recursive folder scan** – Select a folder; all MP4 files in subfolders are processed
- **Configurable frame rate** – Extract every Nth frame (e.g., 6 fps from 30 fps source)
- **Preserve folder structure** – Output mirrors input layout; each video gets its own subfolder
- **EXIF from video to images** – Copies GPS, creation date, and other metadata to extracted frames
- **Per-frame timestamps** – `DateTimeOriginal` set based on frame position in the video

## Requirements

- **Python 3.10+**
- **FFmpeg** – Must be installed and on your system PATH
- **ExifTool** – Must be installed and on your system PATH (for EXIF copying)

### Installing FFmpeg (Windows)

- Download from https://ffmpeg.org/download.html or use `winget install FFmpeg`
- Ensure `ffmpeg` and `ffprobe` are in your PATH

### Installing ExifTool (Windows)

- Download from https://exiftool.org/
- Extract and add the directory containing `exiftool(-k).exe` to your PATH (rename to `exiftool.exe` if needed)

## Installation

```bash
cd "Video converter"
pip install -r requirements.txt
```

## Usage

```bash
python main.py
```

1. Click **Browse** next to Input Folder and select the folder containing your MP4 videos
2. Output folder defaults to `[input_folder]_extracted_frames`; change if desired
3. Set **Target FPS** (e.g., 6) – frames are extracted at this effective rate
4. Set **Source video FPS** (default 30) or use "Auto-detect" (0) to read from each file
5. Enable **Copy EXIF from video to images** if your videos have GPS/metadata
6. Click **Start**

## Output

For each video:

- Frames are saved as `frame_0001.jpg`, `frame_0002.jpg`, etc.
- Each video’s frames go into a subfolder mirroring the input path, e.g.:
  - Input: `C:\Videos\Flight1\clip.mp4`
  - Output: `C:\Videos_extracted_frames\Flight1\clip_frames\frame_0001.jpg`

## License

MIT
