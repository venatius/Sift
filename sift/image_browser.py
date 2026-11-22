"""Paged saved-library review with cancellable background image preparation."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .image_worker import ImageWorker


class ImageBrowser(QDialog):
    def __init__(self, db_path, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.worker = None
        self._closing = False
        self._operation = None
        self._recognition_summary = None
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
        self.similar_btn = QPushButton("Find similar images")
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
        self.preview.setAccessibleName("Selected file preview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(144)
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
        actions = QHBoxLayout()
        for control in (self.prepare_btn, self.recognize_btn, self.force_check):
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
        browse_layout.addLayout(search_row)
        browse_layout.addLayout(filters)
        browse_layout.addLayout(actions)
        inspector = QWidget()
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.setContentsMargins(8, 0, 0, 0)
        inspector_layout.addWidget(self.preview)
        inspector_layout.addWidget(self.similar_btn)
        inspector_layout.addWidget(self.details, 1)
        inspector_layout.addWidget(self.matches, 2)
        panes = QSplitter()
        panes.setChildrenCollapsible(False)
        panes.addWidget(self.tree)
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
        title = QLabel("Library review")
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
        self.similar_btn.clicked.connect(self.find_similar)
        self.cancel_btn.clicked.connect(self.cancel_job)
        self.previous_btn.clicked.connect(self.previous_page)
        self.next_btn.clicked.connect(self.next_page)
        self.close_btn.clicked.connect(self.reject)
        self.tree.itemSelectionChanged.connect(self.show_selection)
        self.root_filter.currentIndexChanged.connect(self.on_filter_edited)
        self.status_filter.currentIndexChanged.connect(self.on_filter_edited)
        self.search.textChanged.connect(self.on_filter_edited)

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
            self.prepare_btn,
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
        self.status_label.setText(
            f"{len(self._rows)} files · Page {len(self._history) + 1}"
            if self._rows
            else "No files match these filters"
        )
        self.details.setPlainText("Select a record to see its saved path and any preview error.")
        if not self._rows and self.tabs.currentIndex() == 2:
            self.details.setPlainText(
                "No matching screenshots or clutter. Prepare previews, then choose Categorize locally."
            )

    def clear_matches(self):
        self.matches.clear()
        self.matches.hide()

    def show_selection(self):
        self.clear_matches()
        items = self.tree.selectedItems()
        if not items:
            self.preview.setText("Select a file to preview")
            self.details.clear()
            if self.worker is None:
                self.set_busy(False)
            return
        row = items[0].data(0, Qt.ItemDataRole.UserRole)
        pixmap = items[0].icon(0).pixmap(QSize(192, 144))
        if pixmap.isNull():
            message = "Video · metadata only" if row.get("media_kind") == "video" else "No preview"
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
        self.status_label.setText("Image job failed")
        self.details.setPlainText(message)
        if self._operation == "duplicates":
            self.duplicate_report.setPlainText(f"Could not load exact duplicates:\n{message}")

    def on_cancelled(self):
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
        elif self._recognition_summary is not None:
            summary = self._recognition_summary
            self._recognition_summary = None
            self.load_first_page()
            self.on_progress(summary)

    def reject(self):
        if self.worker is not None:
            self._closing = True
            self.cancel_job()
        else:
            super().reject()

    def closeEvent(self, event):
        if self.worker is not None:
            self._closing = True
            self.cancel_job()
            event.ignore()
        else:
            event.accept()
