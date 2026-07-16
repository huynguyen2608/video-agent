from __future__ import annotations

import os
from pathlib import Path
import sys

from PySide6.QtCore import Qt, QStandardPaths, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .models import JobRecord, MediaAsset, Project
from .media_engine import MediaEngineError, create_proxy, extract_audio, inspect_capabilities, probe_media
from .styles import APP_STYLE
from .subtitles import load_srt, ms_to_timestamp, parse_srt, serialize_srt, validate_cues


VIDEO_FILTER = "Video (*.mp4 *.mov *.mkv *.webm *.avi *.m4v);;Tất cả tệp (*)"
STEPS = ["Nguồn", "Lời thoại", "Dịch", "Phụ đề & Giọng", "Biên tập", "Xuất"]


class MediaWorker(QThread):
    progress = Signal(int)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, kind: str, source: Path, destination: Path, duration_ms: int):
        super().__init__()
        self.kind = kind
        self.source = source
        self.destination = destination
        self.duration_ms = duration_ms

    def run(self):
        try:
            function = create_proxy if self.kind == "proxy" else extract_audio
            result = function(
                self.source, self.destination, duration_ms=self.duration_ms,
                progress_callback=self.progress.emit, is_cancelled=self.isInterruptionRequested,
            )
            if self.isInterruptionRequested():
                self.failed.emit("Tác vụ đã bị hủy")
            else:
                self.completed.emit(str(result))
        except MediaEngineError as error:
            self.failed.emit(str(error))


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


def human_duration(milliseconds: int) -> str:
    seconds = max(0, milliseconds // 1000)
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


class DropCard(QFrame):
    def __init__(self, on_file):
        super().__init__()
        self.on_file = on_file
        self.setObjectName("DropCard")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 30, 28, 30)
        layout.setSpacing(8)
        icon = QLabel("＋")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet("font-size: 36px; color: #69adff;")
        title = QLabel("Import video từ máy")
        title.setObjectName("SectionTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint = QLabel("Nhấp để chọn tệp hoặc kéo-thả video vào đây\nKhông sửa đổi video gốc")
        hint.setObjectName("Muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)
        layout.addWidget(title)
        layout.addWidget(hint)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.on_file()
        super().mousePressEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.on_file(paths[0])
            event.acceptProposedAction()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.project = Project()
        self.project_path: Path | None = None
        self.current_media_path = ""
        self.active_worker: MediaWorker | None = None
        self.active_job: JobRecord | None = None
        self.setWindowTitle("Video Agent Desktop")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)

        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.75)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.positionChanged.connect(self._position_changed)
        self.player.mediaStatusChanged.connect(self._media_status_changed)

        self._build_actions()
        self._build_ui()
        self._sync_from_project()
        QTimer.singleShot(0, self._check_media_engine)

        self.autosave_timer = QTimer(self)
        self.autosave_timer.setInterval(30000)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start()

    def _build_actions(self):
        new_action = QAction("Dự án mới", self)
        new_action.setShortcut("Ctrl+N")
        new_action.triggered.connect(self.new_project)
        open_action = QAction("Mở dự án…", self)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.open_project)
        save_action = QAction("Lưu dự án", self)
        save_action.setShortcut("Ctrl+S")
        save_action.triggered.connect(self.save_project)
        import_action = QAction("Import video…", self)
        import_action.setShortcut("Ctrl+I")
        import_action.triggered.connect(self.pick_local_video)

        menu = self.menuBar().addMenu("Dự án")
        menu.addActions([new_action, open_action, save_action])
        source_menu = self.menuBar().addMenu("Nguồn")
        source_menu.addAction(import_action)

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("Root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._top_bar())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._sidebar())
        self.pages = QStackedWidget()
        self.pages.addWidget(self._source_page())
        self.pages.addWidget(self._speech_page())
        self.pages.addWidget(self._translation_page())
        self.pages.addWidget(self._subtitle_voice_page())
        self.pages.addWidget(self._edit_page())
        self.pages.addWidget(self._export_page())
        body.addWidget(self.pages, 1)
        body_widget = QWidget()
        body_widget.setLayout(body)
        outer.addWidget(body_widget, 1)
        self.setCentralWidget(root)
        self.statusBar().showMessage("Sẵn sàng · Chế độ Offline · Không phát sinh quota")

    def _top_bar(self):
        bar = QFrame()
        bar.setObjectName("TopBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 11, 20, 11)
        brand = QLabel("Video Agent")
        brand.setObjectName("Brand")
        self.project_name_label = QLabel()
        self.project_name_label.setObjectName("ProjectName")
        offline = QLabel("● OFFLINE")
        offline.setObjectName("Badge")
        save = QPushButton("Lưu dự án")
        save.setObjectName("Secondary")
        save.clicked.connect(self.save_project)
        layout.addWidget(brand)
        layout.addSpacing(18)
        layout.addWidget(self.project_name_label)
        layout.addStretch()
        layout.addWidget(offline)
        layout.addSpacing(10)
        layout.addWidget(save)
        return bar

    def _sidebar(self):
        panel = QFrame()
        panel.setObjectName("Sidebar")
        panel.setFixedWidth(220)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 20, 12, 18)
        layout.setSpacing(5)
        caption = QLabel("QUY TRÌNH")
        caption.setObjectName("Muted")
        caption.setStyleSheet("font-size: 11px; font-weight: 700; padding: 0 10px 8px;")
        layout.addWidget(caption)
        self.nav_buttons = []
        for index, step in enumerate(STEPS):
            button = QPushButton(f"{index + 1:02d}   {step}")
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, i=index: self.select_step(i))
            layout.addWidget(button)
            self.nav_buttons.append(button)
        layout.addStretch()
        jobs = self._card()
        jobs_layout = QVBoxLayout(jobs)
        jobs_layout.addWidget(self._label("Job Center", "SectionTitle"))
        self.job_label = self._label("Không có tác vụ đang chạy", "Muted")
        self.job_label.setWordWrap(True)
        jobs_layout.addWidget(self.job_label)
        self.job_progress = QProgressBar()
        self.job_progress.setRange(0, 100)
        self.job_progress.hide()
        jobs_layout.addWidget(self.job_progress)
        self.cancel_job_button = QPushButton("Hủy tác vụ")
        self.cancel_job_button.setObjectName("Danger")
        self.cancel_job_button.clicked.connect(self.cancel_active_job)
        self.cancel_job_button.hide()
        jobs_layout.addWidget(self.cancel_job_button)
        layout.addWidget(jobs)
        self.nav_buttons[0].setChecked(True)
        return panel

    def _page_shell(self, title: str, subtitle: str):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 26, 30, 26)
        layout.setSpacing(18)
        heading = QLabel(title)
        heading.setObjectName("Title")
        description = QLabel(subtitle)
        description.setObjectName("Muted")
        description.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(description)
        return page, layout

    def _source_page(self):
        page, layout = self._page_shell("Chọn nguồn video", "Tải từ nền tảng hoặc dùng video có sẵn trên máy. Hai nhánh sẽ đi vào cùng một pipeline xử lý.")
        choices = QHBoxLayout()
        self.drop_card = DropCard(self.pick_local_video)
        choices.addWidget(self.drop_card, 1)

        url_card = self._card()
        url_layout = QVBoxLayout(url_card)
        url_layout.setContentsMargins(24, 24, 24, 24)
        url_layout.addWidget(self._label("Tải từ Douyin / Bilibili", "SectionTitle"))
        url_layout.addWidget(self._label("Dán liên kết công khai. Downloader adapter sẽ kiểm tra nguồn trước khi tải.", "Muted"))
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://www.douyin.com/video/…")
        url_layout.addWidget(self.url_input)
        download = QPushButton("Kiểm tra liên kết")
        download.setObjectName("Primary")
        download.clicked.connect(self.check_url)
        url_layout.addWidget(download)
        url_layout.addStretch()
        choices.addWidget(url_card, 1)
        layout.addLayout(choices)

        self.media_card = self._card()
        media_layout = QVBoxLayout(self.media_card)
        media_layout.setContentsMargins(20, 18, 20, 18)
        row = QHBoxLayout()
        row.addWidget(self._label("Video đã chọn", "SectionTitle"))
        row.addStretch()
        change = QPushButton("Thay video")
        change.setObjectName("Secondary")
        change.clicked.connect(self.pick_local_video)
        row.addWidget(change)
        media_layout.addLayout(row)
        self.media_name = QLabel("Chưa có video")
        self.media_name.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.media_path = self._label("", "Muted")
        self.media_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        media_layout.addWidget(self.media_name)
        media_layout.addWidget(self.media_path)
        self.metadata = QTableWidget(0, 2)
        self.metadata.setHorizontalHeaderLabels(["Thuộc tính", "Giá trị"])
        self.metadata.horizontalHeader().setStretchLastSection(True)
        self.metadata.verticalHeader().setVisible(False)
        self.metadata.setMaximumHeight(190)
        media_layout.addWidget(self.metadata)
        media_actions = QHBoxLayout()
        proxy_button = QPushButton("Tạo proxy xem trước")
        proxy_button.setObjectName("Secondary")
        proxy_button.clicked.connect(self.start_proxy_job)
        audio_button = QPushButton("Tách audio 16 kHz")
        audio_button.setObjectName("Secondary")
        audio_button.clicked.connect(self.start_audio_job)
        media_actions.addWidget(proxy_button)
        media_actions.addWidget(audio_button)
        media_actions.addStretch()
        media_layout.addLayout(media_actions)
        self.rights = QCheckBox("Tôi xác nhận có quyền tải, chỉnh sửa và xuất bản nội dung này")
        self.rights.toggled.connect(self._rights_changed)
        media_layout.addWidget(self.rights)
        continue_button = QPushButton("Tiếp tục đến Lời thoại  →")
        continue_button.setObjectName("Primary")
        continue_button.clicked.connect(lambda: self.select_step(1))
        media_layout.addWidget(continue_button, alignment=Qt.AlignmentFlag.AlignRight)
        self.media_card.hide()
        layout.addWidget(self.media_card)
        layout.addStretch()
        return page

    def _preview_panel(self):
        card = self._card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        self.video_widget = QVideoWidget()
        self.video_widget.setMinimumHeight(340)
        self.video_widget.setStyleSheet("background: #05070d; border-radius: 8px;")
        self.player.setVideoOutput(self.video_widget)
        layout.addWidget(self.video_widget, 1)
        controls = QHBoxLayout()
        play = QPushButton("▶  Phát / Dừng")
        play.setObjectName("Secondary")
        play.clicked.connect(self.toggle_play)
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.sliderMoved.connect(self.player.setPosition)
        self.time_label = self._label("00:00 / 00:00", "Muted")
        controls.addWidget(play)
        controls.addWidget(self.position_slider, 1)
        controls.addWidget(self.time_label)
        layout.addLayout(controls)
        return card

    def _speech_page(self):
        page, layout = self._page_shell("Lời thoại", "Chọn track âm thanh hoặc phụ đề có sẵn. Chỉ chạy nhận dạng giọng nói khi thực sự cần.")
        columns = QHBoxLayout()
        columns.addWidget(self._preview_panel(), 2)
        settings = self._settings_card("Nguồn lời thoại")
        form = settings.layout()
        self.speech_source = QComboBox()
        self.speech_source.addItems(["Tự động: ưu tiên subtitle có sẵn", "Nhận dạng từ audio", "Import SRT/VTT/ASS"])
        form.addWidget(self._label("Cách lấy lời thoại", "Muted"))
        form.addWidget(self.speech_source)
        self.source_language = QComboBox()
        self.source_language.addItems(["Tự động nhận diện", "Tiếng Trung", "Tiếng Việt", "Tiếng Anh"])
        form.addWidget(self._label("Ngôn ngữ nguồn", "Muted"))
        form.addWidget(self.source_language)
        mode_hint = self._label("Offline: ưu tiên model trên máy. Kết quả được cache theo từng đoạn 10–15 phút.", "Muted")
        mode_hint.setWordWrap(True)
        form.addWidget(mode_hint)
        run_button = QPushButton("Phân tích lời thoại")
        run_button.setObjectName("Primary")
        run_button.clicked.connect(lambda: self.require_engine("Nhận dạng lời thoại", "STT local / subtitle parser"))
        form.addWidget(run_button)
        form.addStretch()
        columns.addWidget(settings, 1)
        layout.addLayout(columns, 1)

        subtitle_card = self._card()
        subtitle_layout = QVBoxLayout(subtitle_card)
        subtitle_header = QHBoxLayout()
        subtitle_header.addWidget(self._label("Timeline lời thoại / phụ đề", "SectionTitle"))
        subtitle_header.addStretch()
        import_srt = QPushButton("Import SRT")
        import_srt.setObjectName("Secondary")
        import_srt.clicked.connect(self.import_srt)
        export_srt = QPushButton("Xuất SRT")
        export_srt.setObjectName("Secondary")
        export_srt.clicked.connect(self.export_srt)
        add_cue = QPushButton("+ Thêm cue")
        add_cue.setObjectName("Secondary")
        add_cue.clicked.connect(self.add_subtitle_cue)
        subtitle_header.addWidget(import_srt)
        subtitle_header.addWidget(export_srt)
        subtitle_header.addWidget(add_cue)
        subtitle_layout.addLayout(subtitle_header)
        self.subtitle_table = QTableWidget(0, 4)
        self.subtitle_table.setHorizontalHeaderLabels(["#", "Bắt đầu", "Kết thúc", "Nội dung"])
        self.subtitle_table.horizontalHeader().setStretchLastSection(True)
        self.subtitle_table.verticalHeader().setVisible(False)
        self.subtitle_table.itemChanged.connect(self._subtitle_table_changed)
        subtitle_layout.addWidget(self.subtitle_table)
        self.subtitle_summary = self._label("Chưa có cue. Import SRT hoặc thêm thủ công.", "Muted")
        subtitle_layout.addWidget(self.subtitle_summary)
        layout.addWidget(subtitle_card, 1)
        return page

    def _translation_page(self):
        page, layout = self._page_shell("Dịch", "Dịch theo cue, giữ timestamp và chỉ gửi những câu chưa có trong bộ nhớ dịch.")
        card = self._settings_card("Thiết lập bản dịch")
        form = card.layout()
        self.target_language = QComboBox()
        self.target_language.addItems(["Tiếng Việt", "Tiếng Anh"])
        self.processing_mode = QComboBox()
        self.processing_mode.addItems(["Offline", "Tiết kiệm", "Cân bằng", "Chất lượng cao", "Tùy chỉnh"])
        self.processing_mode.currentTextChanged.connect(self._mode_changed)
        form.addWidget(self._label("Ngôn ngữ đích", "Muted"))
        form.addWidget(self.target_language)
        form.addWidget(self._label("Chế độ xử lý", "Muted"))
        form.addWidget(self.processing_mode)
        cost = self._label("Ước tính hiện tại: 0 token · 0 phút cloud · 0 ₫", "Badge")
        form.addWidget(cost)
        glossary = QLineEdit()
        glossary.setPlaceholderText("Tên riêng và thuật ngữ, phân cách bằng dấu phẩy")
        form.addWidget(self._label("Glossary dự án", "Muted"))
        form.addWidget(glossary)
        button = QPushButton("Tạo bản dịch nháp")
        button.setObjectName("Primary")
        button.clicked.connect(lambda: self.require_engine("Dịch phụ đề", "translation adapter"))
        form.addWidget(button)
        form.addStretch()
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _subtitle_voice_page(self):
        page, layout = self._page_shell("Phụ đề & Giọng", "Tạo phụ đề có thể di chuyển và lồng tiếng Việt/Anh mà không phải render lại các bước trước.")
        columns = QHBoxLayout()
        subtitle = self._settings_card("Phụ đề")
        form = subtitle.layout()
        self.subtitles_enabled = QCheckBox("Bật phụ đề")
        self.subtitles_enabled.setChecked(True)
        self.subtitle_style = QComboBox()
        self.subtitle_style.addItems(["Trắng viền đen", "Vàng nổi bật", "Nền đen mờ", "Song ngữ", "Tùy chỉnh"])
        self.subtitle_position = QComboBox()
        self.subtitle_position.addItems(["Dưới", "Giữa", "Trên", "Kéo trực tiếp trên preview"])
        form.addWidget(self.subtitles_enabled)
        form.addWidget(self._label("Preset", "Muted"))
        form.addWidget(self.subtitle_style)
        form.addWidget(self._label("Vị trí", "Muted"))
        form.addWidget(self.subtitle_position)
        remove_old = QComboBox()
        remove_old.addItems(["Không che phụ đề cũ", "Mask nền", "Làm mờ", "Crop nếu có thể", "Inpaint (nâng cao)"])
        form.addWidget(self._label("Vùng phụ đề cũ", "Muted"))
        form.addWidget(remove_old)
        form.addStretch()

        voice = self._settings_card("Lồng tiếng")
        voice_form = voice.layout()
        self.dubbing_enabled = QCheckBox("Bật lồng tiếng")
        voice_name = QComboBox()
        voice_name.addItems(["Giọng nữ tự nhiên", "Giọng nam rõ ràng", "Giọng kể chuyện", "Chọn provider…"])
        voice_form.addWidget(self.dubbing_enabled)
        voice_form.addWidget(self._label("Giọng đọc", "Muted"))
        voice_form.addWidget(voice_name)
        preview = QPushButton("Nghe thử một câu")
        preview.setObjectName("Secondary")
        preview.clicked.connect(lambda: self.require_engine("Nghe thử giọng", "TTS adapter"))
        voice_form.addWidget(preview)
        voice_form.addWidget(QCheckBox("Giữ nhạc nền và tự động ducking"))
        voice_form.addWidget(self._label("TTS được cache theo giọng + câu + tốc độ. Sửa style phụ đề không gọi TTS lại.", "Muted"))
        voice_form.addStretch()
        columns.addWidget(subtitle)
        columns.addWidget(voice)
        layout.addLayout(columns)
        layout.addStretch()
        return page

    def _edit_page(self):
        page, layout = self._page_shell("Biên tập", "Các thay đổi không phá hủy video gốc và sẽ được áp dụng trong lúc render.")
        grid = QGridLayout()
        options = [
            ("Tỷ lệ khung hình", ["Giữ nguyên", "16:9", "9:16", "1:1"]),
            ("Tốc độ", ["0.75×", "1.0×", "1.25×", "1.5×", "2.0×"]),
            ("Khung / nền", ["Không", "Nền mờ", "Khung sáng", "Khung tối", "Tùy chỉnh"]),
            ("Màu sắc", ["Gốc", "Tự cân bằng", "Sáng", "Ấm", "Lạnh"]),
        ]
        for i, (title, values) in enumerate(options):
            card = self._settings_card(title)
            combo = QComboBox()
            combo.addItems(values)
            card.layout().addWidget(combo)
            card.layout().addStretch()
            grid.addWidget(card, i // 2, i % 2)
        layout.addLayout(grid)
        notice = self._card()
        notice_layout = QHBoxLayout(notice)
        notice_layout.addWidget(self._label("ⓘ Các hiệu ứng phục vụ biên tập hợp pháp; ứng dụng không cam kết vượt Content ID hoặc né bản quyền.", "Muted"))
        layout.addWidget(notice)
        layout.addStretch()
        return page

    def _export_page(self):
        page, layout = self._page_shell("Xuất", "Kiểm tra chất lượng và tạo trọn bộ video đầy đủ, video ngắn cùng nội dung đăng bài.")
        outputs = self._card()
        output_layout = QVBoxLayout(outputs)
        output_layout.addWidget(self._label("Gói đầu ra", "SectionTitle"))
        for label in ("full-video.mp4  ·  Video hoàn chỉnh", "short-video.mp4  ·  Phiên bản Reels/Shorts", "publish-content.md  ·  Tiêu đề, mô tả, hashtag và chapter"):
            check = QCheckBox(label)
            check.setChecked(True)
            output_layout.addWidget(check)
        row = QHBoxLayout()
        self.short_duration = QSpinBox()
        self.short_duration.setRange(50, 300)
        self.short_duration.setValue(90)
        self.short_duration.setSuffix(" giây")
        self.short_ratio = QComboBox()
        self.short_ratio.addItems(["9:16", "1:1", "16:9"])
        row.addWidget(self._label("Độ dài video ngắn", "Muted"))
        row.addWidget(self.short_duration)
        row.addSpacing(20)
        row.addWidget(self._label("Tỷ lệ", "Muted"))
        row.addWidget(self.short_ratio)
        row.addStretch()
        output_layout.addLayout(row)
        layout.addWidget(outputs)

        quality = self._card()
        quality_layout = QVBoxLayout(quality)
        quality_layout.addWidget(self._label("Quality Gate", "SectionTitle"))
        self.quality_items = QLabel("○ Chưa kiểm tra media\n○ Chưa kiểm tra phụ đề\n○ Chưa kiểm tra âm thanh\n○ Chưa ước tính dung lượng")
        self.quality_items.setObjectName("Muted")
        quality_layout.addWidget(self.quality_items)
        check = QPushButton("Chạy kiểm tra trước xuất")
        check.setObjectName("Secondary")
        check.clicked.connect(self.run_quality_gate)
        quality_layout.addWidget(check, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(quality)
        export = QPushButton("Xuất 3 tệp")
        export.setObjectName("Primary")
        export.clicked.connect(lambda: self.require_engine("Xuất video", "FFmpeg render worker"))
        layout.addWidget(export, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addStretch()
        return page

    def _card(self):
        card = QFrame()
        card.setObjectName("Card")
        return card

    def _settings_card(self, title):
        card = self._card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        layout.addWidget(self._label(title, "SectionTitle"))
        return card

    @staticmethod
    def _label(text, object_name=""):
        label = QLabel(text)
        if object_name:
            label.setObjectName(object_name)
        label.setWordWrap(True)
        return label

    def select_step(self, index):
        if index > 0 and not self.project.asset.path and not self.project.asset.source_url:
            QMessageBox.information(self, "Chưa có video", "Hãy import video từ máy hoặc kiểm tra một liên kết trước.")
            index = 0
        self.pages.setCurrentIndex(index)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)

    def pick_local_video(self, path=None):
        if isinstance(path, bool):
            path = None
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Import video từ máy", "", VIDEO_FILTER)
        if not path:
            return
        source = Path(path)
        if not source.exists() or not source.is_file():
            QMessageBox.warning(self, "Không đọc được tệp", "Tệp đã chọn không tồn tại hoặc không thể truy cập.")
            return
        try:
            info = probe_media(source)
        except MediaEngineError as error:
            QMessageBox.critical(self, "Video không hợp lệ", str(error))
            return
        self.project.asset = MediaAsset(
            origin_type="local", path=str(source.resolve()), managed_copy=False,
            size_bytes=source.stat().st_size, suffix=source.suffix.lower(), duration_ms=info.duration_ms,
            width=info.width, height=info.height, frame_rate=info.frame_rate,
            video_codec=info.video_codec, audio_codec=info.audio_codec,
            audio_channels=info.audio_channels, sample_rate=info.sample_rate,
            container_format=info.container_format,
        )
        self.project.name = source.stem
        self.project.completed_steps = ["Nguồn"]
        self.current_media_path = str(source.resolve())
        self.player.setSource(QUrl.fromLocalFile(self.current_media_path))
        self._sync_from_project()
        self.job_label.setText("✓ Import local hoàn tất\n✓ PyAV/FFmpeg probe hoàn tất")
        self.statusBar().showMessage("Đã liên kết video local · Tệp gốc không bị thay đổi", 7000)

    def check_url(self):
        url = self.url_input.text().strip()
        if not url:
            QMessageBox.information(self, "Thiếu liên kết", "Hãy dán URL Douyin hoặc Bilibili.")
            return
        supported = any(host in url.lower() for host in ("douyin.com", "bilibili.com", "b23.tv"))
        if not supported:
            QMessageBox.warning(self, "Nguồn chưa hỗ trợ", "MVP hiện chỉ nhận liên kết Douyin và Bilibili.")
            return
        QMessageBox.information(
            self,
            "Downloader chưa được cấu hình",
            "Liên kết hợp lệ về định dạng. Downloader adapter sẽ được nối với engine ở giai đoạn tiếp theo. "
            "Bạn có thể Import video từ máy để sử dụng toàn bộ luồng hiện tại.",
        )
        self.job_label.setText("○ Downloader adapter: chưa cấu hình")

    def _sync_from_project(self):
        self.project_name_label.setText(self.project.name)
        self.rights.setChecked(self.project.rights_confirmed)
        asset = self.project.asset
        if asset.path:
            self.media_card.show()
            self.media_name.setText(asset.display_name)
            self.media_path.setText(asset.path)
            self._set_metadata([
                ("Nguồn", "Tệp trên máy · liên kết, không sao chép"),
                ("Container", asset.container_format or asset.suffix.lstrip(".").upper() or "Không rõ"),
                ("Dung lượng", human_size(asset.size_bytes)),
                ("Thời lượng", human_duration(asset.duration_ms) if asset.duration_ms else "Đang đọc…"),
                ("Hình ảnh", f"{asset.width}×{asset.height} · {asset.frame_rate:.3g} fps · {asset.video_codec or 'không có'}"),
                ("Âm thanh", f"{asset.audio_codec or 'không có'} · {asset.audio_channels or 0} kênh · {asset.sample_rate or 0} Hz"),
                ("Trạng thái", "Sẵn sàng xử lý"),
            ])
        else:
            self.media_card.hide()
        self._refresh_subtitle_table()

    def _set_metadata(self, rows):
        self.metadata.setRowCount(len(rows))
        for row, (key, value) in enumerate(rows):
            self.metadata.setItem(row, 0, QTableWidgetItem(key))
            self.metadata.setItem(row, 1, QTableWidgetItem(value))
        self.metadata.resizeColumnsToContents()

    def _duration_changed(self, duration):
        self.position_slider.setRange(0, duration)
        self.project.asset.duration_ms = duration
        if self.project.asset.path:
            self._sync_from_project()

    def _position_changed(self, position):
        self.position_slider.setValue(position)
        self.time_label.setText(f"{human_duration(position)} / {human_duration(self.player.duration())}")

    def _media_status_changed(self, status):
        if status == QMediaPlayer.MediaStatus.InvalidMedia:
            self.job_label.setText("! Qt Multimedia không thể phát tệp này\nPipeline FFmpeg có thể vẫn hỗ trợ sau khi cài engine")

    def _check_media_engine(self):
        try:
            capabilities = inspect_capabilities()
        except MediaEngineError as error:
            self.statusBar().showMessage(f"FFmpeg chưa sẵn sàng: {error}")
            return
        version = capabilities.version.replace("ffmpeg version ", "FFmpeg ").split(" Copyright")[0]
        codec = "H.264 sẵn sàng" if capabilities.has_h264 else "thiếu H.264 encoder"
        self.statusBar().showMessage(f"Offline · {version} · {codec} · Không phát sinh quota")

    def _artifact_directory(self) -> Path:
        root = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation))
        path = root / "projects" / self.project.id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def start_proxy_job(self):
        if not self.project.asset.path:
            return
        destination = self._artifact_directory() / "preview-proxy.mp4"
        if destination.is_file():
            self.project.asset.proxy_path = str(destination)
            self.current_media_path = str(destination)
            self.player.setSource(QUrl.fromLocalFile(str(destination)))
            self.statusBar().showMessage("Đang dùng proxy đã cache", 5000)
            return
        self._start_media_job("proxy", "Tạo proxy H.264/AAC", destination)

    def start_audio_job(self):
        if not self.project.asset.path:
            return
        destination = self._artifact_directory() / "speech-16khz.wav"
        if destination.is_file():
            self.project.asset.extracted_audio_path = str(destination)
            self.statusBar().showMessage("Audio 16 kHz đã có trong cache", 5000)
            return
        self._start_media_job("audio", "Tách audio WAV 16 kHz", destination)

    def _start_media_job(self, kind: str, label: str, destination: Path):
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        job = JobRecord(kind=kind, label=label, status="running")
        self.project.jobs.append(job)
        self.active_job = job
        self.active_worker = MediaWorker(
            kind, Path(self.project.asset.path), destination, self.project.asset.duration_ms
        )
        self.active_worker.progress.connect(self._job_progress_changed)
        self.active_worker.completed.connect(self._job_completed)
        self.active_worker.failed.connect(self._job_failed)
        self.job_label.setText(f"● {label}")
        self.job_progress.setValue(0)
        self.job_progress.show()
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        self.active_worker.start()

    def _job_progress_changed(self, value: int):
        self.job_progress.setValue(value)
        if self.active_job:
            self.active_job.progress = value

    def _job_completed(self, output_path: str):
        if not self.active_job:
            return
        self.active_job.status = "completed"
        self.active_job.progress = 100
        self.active_job.output_path = output_path
        if self.active_job.kind == "proxy":
            self.project.asset.proxy_path = output_path
            self.current_media_path = output_path
            self.player.setSource(QUrl.fromLocalFile(output_path))
        else:
            self.project.asset.extracted_audio_path = output_path
        self.job_label.setText(f"✓ {self.active_job.label} hoàn tất")
        self.job_progress.setValue(100)
        self.cancel_job_button.hide()
        self.statusBar().showMessage(f"Đã tạo artifact: {Path(output_path).name}", 7000)
        self.autosave()
        self.active_worker = None
        self.active_job = None

    def _job_failed(self, error: str):
        if self.active_job:
            self.active_job.status = "cancelled" if "hủy" in error.lower() else "failed"
            self.active_job.error = error
            self.job_label.setText(f"! {self.active_job.label}: {error}")
        self.job_progress.hide()
        self.cancel_job_button.hide()
        self.active_worker = None
        self.active_job = None

    def cancel_active_job(self):
        if self.active_worker and self.active_worker.isRunning():
            self.cancel_job_button.setEnabled(False)
            self.job_label.setText("Đang hủy tác vụ…")
            self.active_worker.requestInterruption()

    def toggle_play(self):
        if not self.current_media_path:
            QMessageBox.information(self, "Chưa có preview", "Hãy import video từ máy trước.")
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _rights_changed(self, checked):
        self.project.rights_confirmed = checked

    def _mode_changed(self, mode):
        if mode != "Offline":
            self.statusBar().showMessage(f"Chế độ {mode}: sẽ yêu cầu cấu hình provider và duyệt chi phí trước khi chạy")
        else:
            self.statusBar().showMessage("Chế độ Offline · Không phát sinh quota")

    def run_quality_gate(self):
        if not self.project.asset.path:
            self.quality_items.setText("✕ Chưa có video đầu vào")
            return
        exists = Path(self.project.asset.path).exists()
        rights = self.project.rights_confirmed
        self.quality_items.setText(
            f"{'✓' if exists else '✕'} Tệp nguồn có thể truy cập\n"
            f"{'✓' if self.project.asset.duration_ms else '○'} Đã đọc thời lượng media\n"
            f"{'✓' if rights else '!'} Xác nhận quyền sử dụng\n"
            "○ Subtitle/audio QC sẽ khả dụng khi nối engine\n"
            "○ Chưa render nên chưa thể kiểm tra A/V sync và dung lượng đầu ra"
        )

    def require_engine(self, action, engine):
        QMessageBox.information(
            self,
            f"{action} · chưa cấu hình engine",
            f"Giao diện và cấu hình cho “{action}” đã sẵn sàng. Cần nối {engine} để thực thi thật. "
            "Ứng dụng không tạo kết quả giả.",
        )
        self.job_label.setText(f"○ {action}: đang chờ {engine}")

    def _collect_settings(self):
        self.project.settings.source_language = self.source_language.currentText()
        self.project.settings.target_language = self.target_language.currentText()
        self.project.settings.processing_mode = self.processing_mode.currentText()
        self.project.settings.subtitles_enabled = self.subtitles_enabled.isChecked()
        self.project.settings.dubbing_enabled = self.dubbing_enabled.isChecked()
        self.project.settings.subtitle_position = self.subtitle_position.currentText()
        self.project.settings.subtitle_style = self.subtitle_style.currentText()
        self.project.settings.short_duration_seconds = self.short_duration.value()
        self.project.settings.short_aspect_ratio = self.short_ratio.currentText()

    def import_srt(self):
        selected, _ = QFileDialog.getOpenFileName(self, "Import phụ đề", "", "SubRip Subtitle (*.srt)")
        if not selected:
            return
        try:
            cues = load_srt(Path(selected))
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Không thể đọc phụ đề", str(error))
            return
        if not cues:
            QMessageBox.warning(self, "Phụ đề trống", "Không tìm thấy cue SRT hợp lệ trong tệp.")
            return
        self.project.subtitle_cues = cues
        if "Lời thoại" not in self.project.completed_steps:
            self.project.completed_steps.append("Lời thoại")
        self._refresh_subtitle_table()
        self.job_label.setText(f"✓ Import SRT hoàn tất · {len(cues)} cue")
        self.statusBar().showMessage(f"Đã import {len(cues)} cue phụ đề", 6000)

    def export_srt(self):
        self._sync_cues_from_table()
        if not self.project.subtitle_cues:
            QMessageBox.information(self, "Chưa có phụ đề", "Hãy import hoặc thêm cue trước khi xuất.")
            return
        selected, _ = QFileDialog.getSaveFileName(self, "Xuất phụ đề SRT", "subtitles.srt", "SubRip Subtitle (*.srt)")
        if not selected:
            return
        try:
            Path(selected).write_text(serialize_srt(self.project.subtitle_cues), encoding="utf-8-sig")
        except OSError as error:
            QMessageBox.critical(self, "Không thể xuất phụ đề", str(error))
            return
        self.statusBar().showMessage(f"Đã xuất phụ đề: {Path(selected).name}", 6000)

    def add_subtitle_cue(self):
        from .models import SubtitleCue

        last_end = self.project.subtitle_cues[-1].end_ms if self.project.subtitle_cues else 0
        self.project.subtitle_cues.append(SubtitleCue(last_end, last_end + 2000, "Nhập nội dung…", "manual"))
        self._refresh_subtitle_table()
        self.subtitle_table.editItem(self.subtitle_table.item(self.subtitle_table.rowCount() - 1, 3))

    def _refresh_subtitle_table(self):
        if not hasattr(self, "subtitle_table"):
            return
        self.subtitle_table.blockSignals(True)
        cues = self.project.subtitle_cues
        self.subtitle_table.setRowCount(len(cues))
        for row, cue in enumerate(cues):
            number = QTableWidgetItem(str(row + 1))
            number.setFlags(number.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.subtitle_table.setItem(row, 0, number)
            self.subtitle_table.setItem(row, 1, QTableWidgetItem(ms_to_timestamp(cue.start_ms)))
            self.subtitle_table.setItem(row, 2, QTableWidgetItem(ms_to_timestamp(cue.end_ms)))
            self.subtitle_table.setItem(row, 3, QTableWidgetItem(cue.text.replace("\n", " ⏎ ")))
        self.subtitle_table.blockSignals(False)
        issues = validate_cues(cues, self.project.asset.duration_ms)
        if cues:
            self.subtitle_summary.setText(f"{len(cues)} cue · {len(issues)} cảnh báo" + (f" · {issues[0]}" if issues else " · Timeline hợp lệ"))
        else:
            self.subtitle_summary.setText("Chưa có cue. Import SRT hoặc thêm thủ công.")

    def _subtitle_table_changed(self, _item):
        self._sync_cues_from_table()
        issues = validate_cues(self.project.subtitle_cues, self.project.asset.duration_ms)
        self.subtitle_summary.setText(f"{len(self.project.subtitle_cues)} cue · {len(issues)} cảnh báo" + (f" · {issues[0]}" if issues else " · Timeline hợp lệ"))

    def _sync_cues_from_table(self):
        from .models import SubtitleCue

        cues = []
        for row in range(self.subtitle_table.rowCount()):
            start_item = self.subtitle_table.item(row, 1)
            end_item = self.subtitle_table.item(row, 2)
            text_item = self.subtitle_table.item(row, 3)
            if not (start_item and end_item and text_item):
                continue
            parsed = parse_srt(f"1\n{start_item.text()} --> {end_item.text()}\n{text_item.text().replace(' ⏎ ', chr(10))}")
            if parsed:
                parsed[0].source = "edited"
                cues.append(parsed[0])
        self.project.subtitle_cues = cues

    def save_project(self):
        self._collect_settings()
        if self.project_path is None:
            default = f"{self.project.name}.videoagent.json"
            selected, _ = QFileDialog.getSaveFileName(self, "Lưu dự án", default, "Video Agent Project (*.videoagent.json)")
            if not selected:
                return
            self.project_path = Path(selected)
        try:
            self.project.save(self.project_path)
            self.statusBar().showMessage(f"Đã lưu dự án: {self.project_path.name}", 5000)
        except OSError as error:
            QMessageBox.critical(self, "Không thể lưu dự án", str(error))

    def autosave(self):
        if self.project_path:
            self._collect_settings()
            try:
                self.project.save(self.project_path)
            except OSError:
                pass

    def open_project(self):
        selected, _ = QFileDialog.getOpenFileName(self, "Mở dự án", "", "Video Agent Project (*.videoagent.json)")
        if not selected:
            return
        try:
            project = Project.load(Path(selected))
        except (OSError, ValueError, TypeError) as error:
            QMessageBox.critical(self, "Không thể mở dự án", str(error))
            return
        self.project = project
        self.project_path = Path(selected)
        self.current_media_path = project.asset.path if Path(project.asset.path).exists() else ""
        if self.current_media_path:
            self.player.setSource(QUrl.fromLocalFile(self.current_media_path))
        self._sync_from_project()
        self.statusBar().showMessage("Đã mở dự án", 5000)

    def new_project(self):
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy hủy hoặc chờ tác vụ hiện tại trước khi tạo dự án mới.")
            return
        answer = QMessageBox.question(self, "Dự án mới", "Tạo dự án mới? Hãy lưu thay đổi hiện tại nếu cần.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.player.stop()
        self.player.setSource(QUrl())
        self.project = Project()
        self.project_path = None
        self.current_media_path = ""
        self.url_input.clear()
        self._sync_from_project()
        self.select_step(0)

    def closeEvent(self, event: QCloseEvent):
        if self.active_worker and self.active_worker.isRunning():
            answer = QMessageBox.question(self, "Tác vụ đang chạy", "Hủy tác vụ đang chạy và đóng ứng dụng?")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.active_worker.requestInterruption()
            self.active_worker.wait(5000)
        self.autosave()
        self.player.stop()
        event.accept()


def run() -> int:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication(sys.argv)
    app.setApplicationName("Video Agent Desktop")
    app.setOrganizationName("Video Agent")
    app.setStyleSheet(APP_STYLE)
    window = MainWindow()
    if "--check" in sys.argv:
        capabilities = inspect_capabilities()
        print("Video Agent Desktop: OK")
        print(f"PySide6 UI: OK - {window.pages.count()} workflow steps")
        print(f"FFmpeg engine: OK - {capabilities.version.splitlines()[0]}")
        print(f"H.264 encoder: {'OK' if capabilities.has_h264 else 'MISSING'}")
        window.close()
        return 0
    window.show()
    return app.exec()
