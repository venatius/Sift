"""Paged saved-library review with cancellable background image preparation."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .image_store import REVIEW_CATEGORIES
from .image_worker import ImageWorker


class ImageBrowser(QDialog):
    def __init__(self, db_path, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.worker = None
        self._closing = False
        self._operation = None
        self._recognition_summary = None
        self._analyze_after_preparing = False
        self._reload_after_job = False
        self._video_frames = ()
        self._video_index = 0
        self._video_timer = QTimer(self)
        self._video_timer.timeout.connect(self.advance_video)
        self._after = 0
        self._history = []
        self._rows = []
        self._has_more = False
        self._filters = None
        self._pending_page = None
        self.setWindowTitle("Sift — Library")
        self.resize(1100, 720)
        self.setModal(True)

        self.root_filter = QComboBox()
        self.root_filter.setAccessibleName("Library folder")
        self.root_filter.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.root_filter.setMinimumContentsLength(15)
        self.root_filter.addItem("All saved folders", None)
        self.status_filter = QComboBox()
        self.status_filter.setAccessibleName("Preview status")
        for label, value in (
            ("All files", "all"),
            ("Previews ready", "ready"),
            ("Needs preparation / rescan", "pending"),
            ("Preview failed", "failed"),
            ("Unsupported for preview", "unsupported"),
        ):
            self.status_filter.addItem(label, value)
        self.search = QLineEdit()
        self.search.setAccessibleName("Search saved paths")
        self.search.setPlaceholderText("Search saved paths")
        self.search.setClearButtonEnabled(True)
        self.apply_btn = QPushButton("Apply")
        self.photo_search_btn = QPushButton("Search by description…")
        self.photo_search_btn.clicked.connect(self.search_photos)
        self.category_filter = QComboBox()
        self.category_filter.setAccessibleName("Image category")
        self.category_filter.addItem("All categories", "all")
        for category in ("Screenshots", "Documents", "Everyday photos", "Possible clutter"):
            self.category_filter.addItem(category, category)
        self.kind_filter = QComboBox()
        self.kind_filter.setAccessibleName("Media type")
        for label, value in (
            ("All media", "all"),
            ("Images", "image"),
            ("Videos", "video"),
            ("Audio", "audio"),
            ("Other files", "other"),
        ):
            self.kind_filter.addItem(label, value)
        self.recognize_btn = QPushButton("Categorize locally")
        self.recognize_btn.setToolTip("Categorize saved image previews in the selected folder")
        self.prepare_btn = QPushButton("Prepare previews")
        self.prepare_btn.setToolTip("Build JPEG and PNG previews from the selected folder")
        self.analyze_btn = QPushButton("Analyze photos")
        self.analyze_btn.setProperty("primary", True)
        self.analyze_btn.setToolTip("Prepare previews and categorize them on this PC")
        self.similar_btn = QPushButton("Find similar images")
        self.correct_btn = QPushButton("Edit category…")
        self.correct_btn.clicked.connect(self.correct_category)
        self.video_btn = QPushButton("Play video preview")
        self.video_btn.clicked.connect(self.play_video)
        self.video_btn.setEnabled(False)
        self.video_start = QSpinBox()
        self.video_start.setAccessibleName("Video preview start time")
        self.video_start.setPrefix("Start at ")
        self.video_start.setSuffix(" s")
        self.video_start.hide()
        self.video_btn.hide()
        self.force_check = QCheckBox("Rebuild previews")
        self.cancel_btn = QPushButton("Cancel job")
        self.previous_btn = QPushButton("Previous")
        self.next_btn = QPushButton("Next")
        self.close_btn = QPushButton("Close")
        self.status_label = QLabel("Loading saved library...")
        self.status_label.setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(
            ["File", "Preview status", "Saved path", "Library root", "Category"]
        )
        self.tree.setAccessibleName("Saved library files")
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setIconSize(QSize(56, 56))
        self.tree.hideColumn(2)
        self.tree.hideColumn(3)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setColumnWidth(4, 132)
        self.preview = QLabel("Select a file to preview")
        self.preview.setObjectName("preview")
        self.preview.setAccessibleName("Selected file preview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(144)
        self.gallery = QListWidget()
        self.gallery.setAccessibleName("Media gallery")
        self.gallery.setViewMode(QListView.ViewMode.IconMode)
        self.gallery.setResizeMode(QListView.ResizeMode.Adjust)
        self.gallery.setMovement(QListView.Movement.Static)
        self.gallery.setIconSize(QSize(128, 96))
        self.gallery.setGridSize(QSize(158, 140))
        self.gallery.setWordWrap(True)
        self.view_mode = QComboBox()
        self.view_mode.setAccessibleName("Library layout")
        self.view_mode.addItems(["Gallery", "List"])
        self.library_views = QStackedWidget()
        self.library_views.addWidget(self.gallery)
        self.library_views.addWidget(self.tree)
        self.view_mode.currentIndexChanged.connect(self.library_views.setCurrentIndex)
        self.gallery.currentRowChanged.connect(self.select_gallery_row)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setAccessibleName("Selected file details and job messages")
        self.matches = QTreeWidget()
        self.matches.setHeaderLabels(["Hash distance / 64", "Possible match", "Library root"])
        self.matches.setIconSize(QSize(64, 64))
        self.matches.setAccessibleName("Possible visual matches")
        self.matches.setRootIsDecorated(False)
        self.matches.header().setStretchLastSection(False)
        self.matches.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.matches.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.matches.hideColumn(2)
        self.matches.hide()
        filters = QHBoxLayout()
        for control in (
            self.root_filter,
            self.kind_filter,
            self.status_filter,
            self.category_filter,
        ):
            filters.addWidget(control)
        filters.addStretch()
        filters.addWidget(self.view_mode)
        actions = QHBoxLayout()
        for control in (self.analyze_btn, self.prepare_btn, self.recognize_btn, self.force_check):
            actions.addWidget(control)
        actions.addStretch()
        pages = QHBoxLayout()
        pages.addWidget(self.previous_btn)
        pages.addWidget(self.next_btn)
        pages.addStretch()
        pages.addWidget(self.cancel_btn)
        pages.addWidget(self.close_btn)
        self.tabs = QTabBar()
        for name in ("Browse", "Duplicates", "Screenshots && Clutter"):
            self.tabs.addTab(name)
        self.stack = QStackedWidget()
        browse_panel = QWidget()
        browse_layout = QVBoxLayout(browse_panel)
        browse_layout.setContentsMargins(0, 0, 0, 0)
        search_row = QHBoxLayout()
        search_row.addWidget(self.search, 1)
        search_row.addWidget(self.apply_btn)
        search_row.addWidget(self.photo_search_btn)
        browse_layout.addLayout(search_row)
        browse_layout.addLayout(filters)
        browse_layout.addLayout(actions)
        inspector = QWidget()
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.setContentsMargins(8, 0, 0, 0)
        inspector_layout.addWidget(self.preview)
        inspector_layout.addWidget(self.similar_btn)
        inspector_layout.addWidget(self.correct_btn)
        inspector_layout.addWidget(self.video_btn)
        inspector_layout.addWidget(self.video_start)
        inspector_layout.addWidget(self.details, 1)
        inspector_layout.addWidget(self.matches, 2)
        panes = QSplitter()
        panes.setChildrenCollapsible(False)
        panes.addWidget(self.library_views)
        panes.addWidget(inspector)
        panes.setSizes([680, 360])
        panes.setStretchFactor(0, 2)
        panes.setStretchFactor(1, 1)
        browse_layout.addWidget(panes, 1)
        self.duplicate_report = QPlainTextEdit()
        self.duplicate_report.setReadOnly(True)
        self.duplicate_report.setAccessibleName("Exact duplicate results")
        self.stack.addWidget(browse_panel)
        self.stack.addWidget(self.duplicate_report)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        title = QLabel("Library")
        title.setObjectName("pageTitle")
        local_label = QLabel("ON THIS PC")
        local_label.setObjectName("eyebrow")
        layout.addWidget(local_label)
        font = title.font()
        font.setPointSize(font.pointSize() + 5)
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        layout.addWidget(self.tabs)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.status_label)
        layout.addLayout(pages)
        self.tabs.currentChanged.connect(self.switch_tab)
        self.recognize_btn.clicked.connect(self.recognize_images)
        self.category_filter.currentIndexChanged.connect(self.on_filter_edited)
        self.kind_filter.currentIndexChanged.connect(self.on_filter_edited)
        self.apply_btn.clicked.connect(self.load_first_page)
        self.search.returnPressed.connect(self.load_first_page)
        self.prepare_btn.clicked.connect(self.prepare_images)
        self.analyze_btn.clicked.connect(self.analyze_images)
        self.similar_btn.clicked.connect(self.find_similar)
        self.cancel_btn.clicked.connect(self.cancel_job)
        self.previous_btn.clicked.connect(self.previous_page)
        self.next_btn.clicked.connect(self.next_page)
        self.close_btn.clicked.connect(self.reject)
        self.tree.itemSelectionChanged.connect(self.show_selection)
        self.root_filter.currentIndexChanged.connect(self.on_filter_edited)
        self.status_filter.currentIndexChanged.connect(self.on_filter_edited)
        self.search.textChanged.connect(self.on_filter_edited)
        self.correct_btn.setEnabled(False)

    def filter_values(self):
        return {
            "root_id": self.root_filter.currentData(),
            "text": self.search.text(),
            "status": self.status_filter.currentData(),
            "kind": self.kind_filter.currentData(),
            "category": (
                "review" if self.tabs.currentIndex() == 2 else self.category_filter.currentData()
            ),
        }

    def switch_tab(self, index):
        self._video_timer.stop()
        self.stack.setCurrentIndex(int(index == 1))
        self.category_filter.setVisible(index != 2)
        if index == 1:
            self.duplicate_report.setPlainText("Checking saved fingerprints…")
            self.start_job("duplicates")
        else:
            self.load_first_page()

    def recognize_images(self):
        self.status_label.setText("Categorizing saved previews on this PC…")
        self.start_job("recognize", root_id=self.root_filter.currentData())

    def on_filter_edited(self):
        if self.worker is None:
            self.set_busy(False)

    def set_busy(self, busy):
        for control in (
            self.root_filter,
            self.status_filter,
            self.search,
            self.apply_btn,
            self.photo_search_btn,
            self.prepare_btn,
            self.analyze_btn,
            self.force_check,
            self.tabs,
            self.recognize_btn,
            self.category_filter,
            self.kind_filter,
        ):
            control.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        applied = self.tabs.currentIndex() != 1 and self._filters == self.filter_values()
        self.previous_btn.setEnabled(not busy and applied and bool(self._history))
        self.next_btn.setEnabled(not busy and applied and self._has_more)
        self.tree.setEnabled(not busy)
        self.gallery.setEnabled(not busy)
        selected = self.tree.selectedItems()
        row = selected[0].data(0, Qt.ItemDataRole.UserRole) if selected else {}
        self.video_btn.setEnabled(not busy and applied and row.get("media_kind") == "video")
        self.video_start.setEnabled(self.video_btn.isEnabled())
        self.correct_btn.setEnabled(
            not busy
            and applied
            and bool(row.get("input_sha256"))
            and row["image_status"] == "ready"
        )
        self.similar_btn.setEnabled(
            not busy
            and applied
            and bool(self.tree.selectedItems())
            and self.tree.selectedItems()[0].data(0, Qt.ItemDataRole.UserRole)["image_status"]
            == "ready"
        )

    def start_job(self, operation, **options):
        if self.worker is not None or self._closing:
            return
        self._operation = operation
        self.worker = ImageWorker(self.db_path, operation, **options)
        self.worker.result_ready.connect(self.on_result)
        self.worker.failed.connect(self.on_failed)
        self.worker.cancelled.connect(self.on_cancelled)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished.connect(self.on_finished)
        self.set_busy(True)
        self.worker.start()

    def load_first_page(self):
        if self.worker is not None:
            return
        self.load_page(0, [], self.filter_values())

    def load_page(self, after, history, filters):
        self._pending_page = (after, history, filters)
        self.status_label.setText("Loading saved library...")
        self.start_job("browse", **filters, after=after)

    def next_page(self):
        if self.worker is None and self._has_more and self._rows and self.next_btn.isEnabled():
            self.load_page(self._rows[-1]["id"], [*self._history, self._after], self._filters)

    def previous_page(self):
        if self.worker is None and self._history and self.previous_btn.isEnabled():
            self.load_page(self._history[-1], self._history[:-1], self._filters)

    def prepare_images(self):
        self.clear_matches()
        self.status_label.setText("Preparing images from this folder filter...")
        self.details.setPlainText(
            "Preparation reads eligible saved files in the folder filter; text and preview-status "
            "filters only affect browsing. Cancellation is checked between bounded image decodes."
        )
        self.start_job(
            "prepare", root_id=self.root_filter.currentData(), force=self.force_check.isChecked()
        )

    def analyze_images(self):
        if self.worker is None:
            self._analyze_after_preparing = True
            self.prepare_images()

    def correct_category(self):
        if not self.correct_btn.isEnabled() or self.worker is not None:
            return
        row = self.tree.selectedItems()[0].data(0, Qt.ItemDataRole.UserRole)
        choices = ["Use AI category", *REVIEW_CATEGORIES]
        current = row.get("category") if row.get("category_manual") else choices[0]
        category, accepted = QInputDialog.getItem(
            self, "Edit category", "Category", choices, choices.index(current), False
        )
        if accepted:
            self.start_job(
                "correct",
                file_id=row["id"],
                category=None if category == choices[0] else category,
                expected_sha256=row["input_sha256"],
            )

    def search_photos(self):
        query, accepted = QInputDialog.getText(
            self, "Search by description", "Describe the photo you want to find"
        )
        if accepted and query.strip():
            self._pending_page = (0, [], self.filter_values())
            self.status_label.setText("Searching prepared photos on this PC…")
            self.start_job(
                "photo_search", query=query.strip(), root_id=self.root_filter.currentData()
            )

    def play_video(self):
        if self.video_btn.isEnabled() and self.worker is None:
            row = self.tree.selectedItems()[0].data(0, Qt.ItemDataRole.UserRole)
            self._video_timer.stop()
            self.status_label.setText("Preparing a short video preview…")
            self.start_job("video", row=row, start=self.video_start.value())

    def advance_video(self):
        if self._video_index >= len(self._video_frames):
            self._video_timer.stop()
            self._video_frames = ()
            return
        self.preview.setPixmap(QPixmap.fromImage(self._video_frames[self._video_index]))
        self._video_index += 1

    def find_similar(self):
        items = self.tree.selectedItems()
        if not items or self.worker is not None or not self.similar_btn.isEnabled():
            return
        row = items[0].data(0, Qt.ItemDataRole.UserRole)
        self.clear_matches()
        self.status_label.setText("Comparing saved visual features...")
        self.start_job("similarity", file_id=row["id"], root_id=self._filters["root_id"])

    def cancel_job(self):
        if self.worker is not None:
            self.status_label.setText("Cancelling after the current bounded operation...")
            self.worker.cancel()

    def on_progress(self, summary):
        if "classified" in summary:
            self.status_label.setText(
                f"Local recognition: {summary['classified']} categorized, "
                f"{summary.get('reused', 0)} current, {summary['failed']} failed"
            )
            return
        self.status_label.setText(
            f"Images: {summary['prepared']} prepared, {summary['reused']} reused, "
            f"{summary['failed']} failed, {summary['unsupported']} unsupported"
        )

    def on_result(self, result):
        if self._closing:
            return
        if self._operation == "correct":
            self._reload_after_job = True
            return
        if self._operation == "video":
            from .video_review import PREVIEW_FPS

            self._video_frames = result
            selected = self.tree.currentItem()
            if selected is not None and result:
                poster = QIcon(QPixmap.fromImage(result[0]))
                selected.setIcon(0, poster)
                self.gallery.item(self.tree.indexOfTopLevelItem(selected)).setIcon(poster)
            self._video_index = 0
            self.advance_video()
            self._video_timer.start(round(1000 / PREVIEW_FPS))
            self.status_label.setText("Playing a short silent preview")
            return
        if self._operation == "duplicates":
            groups, empty = result
            lines = [
                f"{len(groups)} exact duplicate groups across all saved folders.",
                f"{empty} empty files (not listed as duplicates). Rescan to refresh saved results.",
            ]
            for number, (_, paths) in enumerate(groups, 1):
                lines.extend((f"\nGroup {number} · {len(paths)} files", *paths))
            self.duplicate_report.setPlainText("\n".join(lines))
            self.status_label.setText("Exact duplicate results ready")
            return
        if self._operation == "recognize":
            self._recognition_summary = result
            return
        if self._operation == "prepare":
            self.on_progress(result)
            lines = ["Preparation complete. Apply filters to load the updated saved previews."]
            lines.extend(f"{path}: {message}" for path, message in result["errors"])
            self.details.setPlainText("\n".join(lines))
            return
        if self._operation == "similarity":
            self.show_matches(result)
            return
        self.clear_matches()
        self._rows = result["rows"]
        self._has_more = result["has_more"]
        self._after, self._history, self._filters = self._pending_page
        selected_root = self.root_filter.currentData()
        self.root_filter.clear()
        self.root_filter.addItem("All saved folders", None)
        for root in result["roots"]:
            self.root_filter.addItem(root["path"], root["id"])
        self.root_filter.setCurrentIndex(max(0, self.root_filter.findData(selected_root)))
        self.gallery.clear()
        self.tree.clear()
        for row in self._rows:
            category = row.get("category") if row["image_status"] == "ready" else None
            label = category + (" · uncertain" if row["uncertain"] else "") if category else ""
            item = QTreeWidgetItem(
                [Path(row["path"]).name, row["image_status"], row["path"], row["root"], label]
            )
            item.setData(0, Qt.ItemDataRole.UserRole, row)
            item.setToolTip(0, row["path"])
            if row["thumbnail"]:
                pixmap = QPixmap()
                if pixmap.loadFromData(row["thumbnail"], "PNG"):
                    item.setIcon(0, QIcon(pixmap))
            self.tree.addTopLevelItem(item)
            tile = QListWidgetItem(item.icon(0), item.text(0))
            if tile.icon().isNull():
                kind = (row.get("media_kind") or "file").title()
                tile.setText(f"{kind}\n{item.text(0)}")
            tile.setToolTip(row["path"])
            self.gallery.addItem(tile)
        self.status_label.setText(
            f"{len(self._rows)} files · Page {len(self._history) + 1}"
            if self._rows
            else "No files match these filters"
        )
        if self._operation == "photo_search":
            self.status_label.setText(
                f"{len(self._rows)} ranked photo matches"
                if self._rows
                else "No prepared photos to search"
            )
        self.details.setPlainText("Select a record to see its saved path and any preview error.")
        if not self._rows and self.tabs.currentIndex() == 2:
            self.details.setPlainText(
                "No matching screenshots or clutter. Prepare previews, then choose Categorize locally."
            )

    def clear_matches(self):
        self.matches.clear()
        self.matches.hide()

    def select_gallery_row(self, index):
        self.tree.setCurrentItem(self.tree.topLevelItem(index) if index >= 0 else None)

    def show_selection(self):
        self._video_timer.stop()
        self._video_frames = ()
        self.clear_matches()
        items = self.tree.selectedItems()
        was_blocked = self.gallery.blockSignals(True)
        self.gallery.setCurrentRow(self.tree.indexOfTopLevelItem(items[0]) if items else -1)
        self.gallery.blockSignals(was_blocked)
        if not items:
            self.video_btn.hide()
            self.video_start.hide()
            self.preview.setText("Select a file to preview")
            self.details.clear()
            if self.worker is None:
                self.set_busy(False)
            return
        row = items[0].data(0, Qt.ItemDataRole.UserRole)
        is_video = row.get("media_kind") == "video"
        self.video_btn.setVisible(is_video)
        self.video_start.setVisible(is_video)
        if is_video:
            self.video_start.setMaximum(max(0, int((row.get("duration_seconds") or 0) - 0.1)))
            self.video_start.setValue(0)
        pixmap = items[0].icon(0).pixmap(QSize(192, 144))
        if pixmap.isNull():
            message = "Use Play video preview" if row.get("media_kind") == "video" else "No preview"
            self.preview.setText(message)
        else:
            self.preview.setPixmap(pixmap)
        suggested = row.get("suggested") if row["image_status"] == "ready" else None
        suggestion = f"\nSuggested name (select and copy): {suggested}" if suggested else ""
        metadata = []
        if row.get("media_kind"):
            metadata.append(row["media_kind"].title())
        if row.get("media_width") and row.get("media_height"):
            metadata.append(f"{row['media_width']} × {row['media_height']}")
        if row.get("duration_seconds") is not None:
            metadata.append(f"{row['duration_seconds']:g} s")
        if row.get("capture_date"):
            metadata.append(row["capture_date"])
        if row.get("category") and row["image_status"] == "ready":
            category = row["category"]
            if row.get("category_manual"):
                category += " (your choice)"
            elif row.get("uncertain"):
                category += " (uncertain)"
            metadata.append(category)
        media_line = f"\n{' · '.join(metadata)}" if metadata else ""
        self.details.setPlainText(
            f"Path: {row['path']}\nRoot: {row['root']}\nSaved size: {row['size']} bytes\n"
            f"Preview: {row['image_status']}{media_line}\n{row['error'] or ''}{suggestion}"
        )
        if self.worker is None:
            self.set_busy(False)

    def show_matches(self, result):
        self.clear_matches()
        for row in result["matches"]:
            item = QTreeWidgetItem([str(row["distance"]), row["path"], row["root"]])
            item.setToolTip(1, f"{row['path']}\nRGB mean difference: {row['colour_delta']} / 255")
            pixmap = QPixmap()
            if row["thumbnail"] and pixmap.loadFromData(row["thumbnail"], "PNG"):
                item.setIcon(1, QIcon(pixmap))
            self.matches.addTopLevelItem(item)
        self.matches.setVisible(bool(result["matches"]))
        self.status_label.setText(
            f"{result['matched']} possible matches across {result['examined']} compared records"
        )
        limit = (
            "Showing the best 100 matches; additional matches are omitted.\n"
            if result["truncated"]
            else ""
        )
        self.details.setPlainText(
            f"Selected image: {result['reference']['path']}\n{limit}"
            "Lower scores indicate more similar edge patterns. Check the Duplicates tab "
            "for exact matches. Results use saved features only."
        )

    def on_failed(self, message):
        self._analyze_after_preparing = False
        self.status_label.setText("Image job failed")
        self.details.setPlainText(message)
        if self._operation == "duplicates":
            self.duplicate_report.setPlainText(f"Could not load exact duplicates:\n{message}")

    def on_cancelled(self):
        self._analyze_after_preparing = False
        self.status_label.setText("Image job cancelled; completed previews are kept")
        if self._operation == "duplicates":
            self.duplicate_report.setPlainText(
                "Duplicate lookup cancelled. Reopen this tab to retry."
            )

    def on_finished(self):
        worker = self.worker
        self.worker = None
        worker.deleteLater()
        self.set_busy(False)
        if self._closing:
            super().reject()
        elif self._reload_after_job:
            self._reload_after_job = False
            self.load_first_page()
        elif self._analyze_after_preparing:
            self._analyze_after_preparing = False
            self.recognize_images()
        elif self._recognition_summary is not None:
            summary = self._recognition_summary
            self._recognition_summary = None
            self.load_first_page()
            self.on_progress(summary)

    def reject(self):
        self._video_timer.stop()
        if self.worker is not None:
            self._closing = True
            self.cancel_job()
        else:
            super().reject()

    def closeEvent(self, event):
        self._video_timer.stop()
        if self.worker is not None:
            self._closing = True
            self.cancel_job()
            event.ignore()
        else:
            event.accept()
