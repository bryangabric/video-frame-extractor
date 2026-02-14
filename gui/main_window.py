"""Main application window for Video Frame Extractor."""

import os
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QCheckBox,
    QProgressBar,
    QTextEdit,
    QGroupBox,
    QFileDialog,
    QMessageBox,
)
from PyQt6.QtGui import QFont

from core.scanner import find_mp4_files
from core.extractor import (
    get_ffmpeg_path,
    get_video_fps,
    compute_frame_step,
    extract_frames,
)
from core.metadata import get_exiftool_path, copy_metadata_to_images


class ExtractionWorker(QThread):
    """Background worker for video extraction."""

    progress = pyqtSignal(int, int)  # current, total videos
    progress_detail = pyqtSignal(str)  # e.g. "Extracting...", "Copying EXIF..."
    log = pyqtSignal(str)
    finished_success = pyqtSignal()
    finished_error = pyqtSignal(str)

    def __init__(
        self,
        input_dir: str,
        output_dir: str,
        target_fps: float,
        source_fps: float,
        copy_exif: bool,
        cancelled: callable,
    ):
        super().__init__()
        self.input_dir = Path(input_dir)
        self.output_dir = Path(output_dir)
        self.target_fps = target_fps
        self.source_fps = source_fps
        self.copy_exif = copy_exif
        self._cancelled = cancelled

    def run(self):
        try:
            videos = find_mp4_files(self.input_dir)
            if not videos:
                self.finished_error.emit("No MP4 files found in the selected folder.")
                return

            self.log.emit(f"Found {len(videos)} MP4 file(s). Starting extraction...")

            for i, video_path in enumerate(videos):
                if self._cancelled():
                    self.log.emit("Cancelled by user.")
                    break

                # Compute output subfolder: mirror structure relative to input
                try:
                    rel = video_path.relative_to(self.input_dir)
                except ValueError:
                    rel = video_path.name
                out_subdir = self.output_dir / rel.parent / (video_path.stem + "_frames")
                out_subdir.mkdir(parents=True, exist_ok=True)

                self.log.emit(f"Processing ({i + 1}/{len(videos)}): {video_path.name}")
                self.progress_detail.emit("Extracting frames...")

                # Get actual FPS if we use auto, else use configured
                fps = self.source_fps
                if fps <= 0:
                    fps = get_video_fps(video_path)
                step = compute_frame_step(fps, self.target_fps)
                self.log.emit(f"  Source {fps:.1f} fps → every {step}th frame (~{fps/step:.1f} fps)")

                # Extract frames
                images = extract_frames(
                    video_path,
                    out_subdir,
                    frame_step=step,
                    cancelled=self._cancelled,
                )

                if images and self.copy_exif:
                    self.progress_detail.emit("Copying EXIF metadata...")
                    self.log.emit(f"  Copying EXIF to {len(images)} images...")
                    copy_metadata_to_images(
                        video_path,
                        images,
                        frame_step=step,
                        copy_exif=True,
                        add_frame_timestamps=True,
                        cancelled=self._cancelled,
                        progress_callback=None,
                    )

                self.progress.emit(i + 1, len(videos))

            if not self._cancelled():
                self.finished_success.emit()
        except InterruptedError:
            self.log.emit("Extraction cancelled.")
        except Exception as e:
            self.finished_error.emit(str(e))


class MainWindow(QMainWindow):
    """Main application window."""

    def __init__(self):
        super().__init__()
        self.worker = None
        self._cancelled = False
        self._init_ui()
        self._check_dependencies()

    def _init_ui(self):
        self.setWindowTitle("Video Frame Extractor")
        self.setMinimumWidth(550)
        self.setMinimumHeight(450)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # Input / Output
        io_group = QGroupBox("Folders")
        io_layout = QVBoxLayout(io_group)

        in_row = QHBoxLayout()
        in_row.addWidget(QLabel("Input Folder:"))
        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("Select folder containing MP4 videos (searched recursively)")
        in_row.addWidget(self.input_edit)
        btn_in = QPushButton("Browse...")
        btn_in.clicked.connect(self._browse_input)
        in_row.addWidget(btn_in)
        io_layout.addLayout(in_row)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("Output Folder:"))
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Default: [input_folder]_extracted_frames")
        out_row.addWidget(self.output_edit)
        btn_out = QPushButton("Browse...")
        btn_out.clicked.connect(self._browse_output)
        out_row.addWidget(btn_out)
        io_layout.addLayout(out_row)

        layout.addWidget(io_group)

        # Frame rate
        fps_group = QGroupBox("Frame Rate")
        fps_layout = QVBoxLayout(fps_group)

        fps_row = QHBoxLayout()
        fps_row.addWidget(QLabel("Target FPS:"))
        self.target_fps_spin = QSpinBox()
        self.target_fps_spin.setRange(1, 30)
        self.target_fps_spin.setValue(6)
        self.target_fps_spin.setSuffix(" fps")
        fps_row.addWidget(self.target_fps_spin)
        fps_row.addWidget(QLabel("(Source video: 30 fps)"))
        fps_row.addStretch()
        fps_layout.addLayout(fps_row)

        self.source_fps_spin = QSpinBox()
        self.source_fps_spin.setRange(0, 120)
        self.source_fps_spin.setValue(30)
        self.source_fps_spin.setSpecialValueText("Auto-detect")
        self.source_fps_spin.setSuffix(" fps")
        fps_row2 = QHBoxLayout()
        fps_row2.addWidget(QLabel("Source video FPS:"))
        fps_row2.addWidget(self.source_fps_spin)
        fps_row2.addStretch()
        fps_layout.addLayout(fps_row2)

        layout.addWidget(fps_group)

        # Options
        opts_group = QGroupBox("Options")
        opts_layout = QVBoxLayout(opts_group)
        self.preserve_structure_cb = QCheckBox("Preserve folder structure")
        self.preserve_structure_cb.setChecked(True)
        opts_layout.addWidget(self.preserve_structure_cb)
        self.copy_exif_cb = QCheckBox("Copy EXIF from video to images (GPS, timestamps)")
        self.copy_exif_cb.setChecked(True)
        opts_layout.addWidget(self.copy_exif_cb)
        layout.addWidget(opts_group)

        # Progress
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #666; font-style: italic;")
        layout.addWidget(self.status_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        # Buttons
        btn_row = QHBoxLayout()
        self.start_btn = QPushButton("Start")
        self.start_btn.clicked.connect(self._start)
        self.start_btn.setDefault(True)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._cancel)
        self.cancel_btn.setEnabled(False)
        btn_row.addWidget(self.start_btn)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # Log
        log_label = QLabel("Log:")
        layout.addWidget(log_label)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 9))
        self.log_text.setMaximumHeight(150)
        layout.addWidget(self.log_text)

    def _check_dependencies(self):
        missing = []
        if not get_ffmpeg_path():
            missing.append("FFmpeg")
        if not get_exiftool_path():
            missing.append("ExifTool")
        if missing:
            msg = (
                f"Warning: {', '.join(missing)} not found. "
                "Install and add to PATH, or place in a standard location:\n"
                "• FFmpeg: https://ffmpeg.org/download.html (or: winget install FFmpeg)\n"
                "• ExifTool: https://exiftool.org (extract and add folder to PATH)"
            )
            self._log(msg)

    def _log(self, msg: str):
        self.log_text.append(msg)
        self.log_text.verticalScrollBar().setValue(self.log_text.verticalScrollBar().maximum())

    def _browse_input(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Input Folder")
        if folder:
            self.input_edit.setText(folder)
            if not self.output_edit.text():
                base = Path(folder)
                self.output_edit.setText(str(base.parent / (base.name + "_extracted_frames")))

    def _browse_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if folder:
            self.output_edit.setText(folder)

    def _start(self):
        input_dir = self.input_edit.text().strip()
        if not input_dir or not Path(input_dir).is_dir():
            QMessageBox.warning(self, "Invalid Input", "Please select a valid input folder.")
            return

        output_dir = self.output_edit.text().strip()
        if not output_dir:
            base = Path(input_dir)
            output_dir = str(base.parent / (base.name + "_extracted_frames"))
            self.output_edit.setText(output_dir)
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        self._cancelled = False
        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress_bar.setValue(0)
        self.log_text.clear()

        self.worker = ExtractionWorker(
            input_dir=input_dir,
            output_dir=output_dir,
            target_fps=float(self.target_fps_spin.value()),
            source_fps=float(self.source_fps_spin.value()) if self.source_fps_spin.value() > 0 else 0,
            copy_exif=self.copy_exif_cb.isChecked(),
            cancelled=lambda: self._cancelled,
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.progress_detail.connect(self.status_label.setText)
        self.worker.log.connect(self._log)
        self.worker.finished_success.connect(self._on_finished)
        self.worker.finished_error.connect(self._on_error)
        self.worker.start()

    def _cancel(self):
        self._cancelled = True

    def _on_progress(self, current: int, total: int):
        pct = int(100 * current / total) if total else 0
        self.progress_bar.setValue(pct)

    def _on_finished(self):
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.status_label.setText("")
        self._log("Done!")
        QMessageBox.information(self, "Complete", "Frame extraction completed successfully.")

    def _on_error(self, msg: str):
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.status_label.setText("")
        self._log(f"Error: {msg}")
        QMessageBox.critical(self, "Error", msg)
