"""Batch workspace: original files converted in place; chosen photos go to the photo editor for detailed edits."""
from copy import deepcopy
from pathlib import Path
import time

from PyQt5.QtCore import Qt, QSize, QTimer, QItemSelectionModel
from PyQt5.QtGui import QIcon, QImage, QPixmap
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QListWidget, QListWidgetItem,
                             QPushButton, QSplitter, QScrollArea, QDoubleSpinBox, QCheckBox, QLineEdit, QFileDialog,
                             QProgressBar, QMenu, QComboBox, QSpinBox, QAbstractItemView)

from core.batch import (BatchRenderer, COMMON_KEYS, add_items, batch_of, expand_paths, output_name)
from core.project import Project
from core.render_engine import to_pixels
from core.studio_render import RenderCancelled
from core.studio_export import export_image
from ui.editor_i18n import localize
from ui.studio_canvas import CurveEditor, curve_panel
from ui.studio_style import FactorSpin, fold_section, slider_row

COMMON_DEFAULTS = {"exposure": 0., "contrast": 1., "temperature": 0., "saturation": 1., "sharpness": 0.}
EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "TIFF": ".tif", "WEBP": ".webp"}


def pixmap_of(pixels):
    h, w, channels = pixels.shape
    image = QImage(pixels.data, w, h, pixels.strides[0], QImage.Format_RGBA8888 if channels == 4 else QImage.Format_RGB888)
    return QPixmap.fromImage(image.copy())


class DropPage(QWidget):
    """Whole batch page takes dropped files and folders."""

    def __init__(self, on_drop):
        super().__init__(); self.on_drop = on_drop; self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls(): event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths: event.acceptProposedAction(); self.on_drop(paths)


class FitLabel(QLabel):
    """Keeps its picture scaled to the space it has."""

    def __init__(self, text):
        super().__init__(text); self.source = None
        self.setAlignment(Qt.AlignCenter); self.setMinimumSize(200, 160); self.setWordWrap(True)

    def show_pixmap(self, pixmap):
        self.source = pixmap; self._fit()

    def show_text(self, text):
        self.source = None; self.setPixmap(QPixmap()); self.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event); self._fit()

    def _fit(self):
        if self.source is not None:
            self.setPixmap(self.source.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))


class EditorBatch:
    # ---------- building ----------
    def _export_form(self):
        """Output widgets shared with photo export; their values live in ui.options.studio_export."""
        t = lambda text: localize(text, self)
        self.format = QComboBox(); self.format.addItems(["JPEG", "PNG", "TIFF", "WEBP"])
        self.quality = QSpinBox(); self.quality.setRange(1, 100); self.quality.setValue(100)
        self.bits = QComboBox(); self.bits.addItems(["16", "8"])
        self.long_side = QSpinBox(); self.long_side.setRange(0, 30000); self.long_side.setSpecialValueText(t("원본 크기")); self.long_side.setSuffix(" px")
        self.dpi = QSpinBox(); self.dpi.setRange(1, 9600); self.dpi.setValue(300)
        self.metadata = QComboBox()
        for text, value in [(t("유지"), "keep"), (t("GPS만 제거"), "remove_gps"), (t("모두 제거"), "remove_all")]:
            self.metadata.addItem(text, value)
        self.suffix = QLineEdit("_edited")
        self.collision = QComboBox()
        for text, value in [(t("새 번호"), "rename"), (t("건너뛰기"), "skip"), (t("출력 덮어쓰기"), "overwrite")]:
            self.collision.addItem(text, value)
        for widget in (self.format, self.bits, self.metadata, self.collision): widget.currentIndexChanged.connect(self.export_settings_changed)
        for widget in (self.quality, self.long_side, self.dpi):
            widget.setKeyboardTracking(False); widget.valueChanged.connect(self.export_settings_changed)
        self.suffix.editingFinished.connect(self.export_settings_changed)
        self.format.currentTextChanged.connect(self.update_format_rows)
        self.batch_folder = QLineEdit(); self.batch_folder.setReadOnly(True); self.batch_folder.setPlaceholderText(t("원본과 같은 폴더"))
        # Path on its own line so long folders stay readable; the two buttons sit under it.
        folder_row = QWidget(); column = QVBoxLayout(folder_row); column.setContentsMargins(0, 0, 0, 0); column.setSpacing(4)
        column.addWidget(self.batch_folder); box = QHBoxLayout(); box.setSpacing(4); column.addLayout(box)
        pick = QPushButton(t("찾기")); pick.clicked.connect(self.batch_pick_folder); box.addWidget(pick)
        same = QPushButton(t("원본 폴더")); same.setToolTip(t("변환한 파일을 원본 옆에 저장합니다.")); same.clicked.connect(lambda: self.batch_set_folder(None)); box.addWidget(same)
        self.export_form = form = QFormLayout(); form.setVerticalSpacing(8)
        for label, widget in [(t("파일 형식"), self.format), (t("품질"), self.quality), (t("PNG 비트 깊이"), self.bits),
                              (t("긴 변"), self.long_side), ("DPI", self.dpi), ("EXIF", self.metadata),
                              (t("저장 폴더"), folder_row), (t("이름 뒤에 붙이기"), self.suffix), (t("이름 충돌"), self.collision)]:
            form.addRow(label, widget)
        box = QWidget(); box.setLayout(form)
        return box

    def update_format_rows(self, *_):
        for widget, show in ((self.quality, self.format.currentText() in ("JPEG", "WEBP")), (self.bits, self.format.currentText() == "PNG")):
            widget.setVisible(show); self.export_form.labelForField(widget).setVisible(show)

    def _batch_tab(self):
        t = lambda text: localize(text, self)
        self.batch_status, self.batch_icons, self.batch_thumb_failed = {}, {}, set()
        self.batch_preview_token, self.batch_preview_job, self.batch_preview_again = 0, None, False
        self.batch_drag_values, self.batch_job = {}, None
        page = DropPage(self.batch_add_paths)
        outer = QVBoxLayout(page); outer.setContentsMargins(12, 10, 12, 10); outer.setSpacing(8)
        self.batch_split = split = QSplitter(Qt.Horizontal); split.setChildrenCollapsible(False)
        outer.addWidget(split, 1)

        left = QWidget(); box = QVBoxLayout(left); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(6)
        self.batch_count = QLabel(t("파일 목록")); self.batch_count.setStyleSheet("font-weight:600"); box.addWidget(self.batch_count)
        self.batch_list = QListWidget(); self.batch_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.batch_list.setIconSize(QSize(64, 48)); self.batch_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.batch_list.customContextMenuRequested.connect(self.batch_menu)
        self.batch_list.currentItemChanged.connect(lambda *_: self.batch_request_preview())
        self.batch_list.itemSelectionChanged.connect(self.batch_update_buttons)
        self.batch_list.itemDoubleClicked.connect(lambda *_: self.batch_detail())
        box.addWidget(self.batch_list, 1)
        row = QHBoxLayout(); row.setSpacing(4)
        for text, callback in ((t("파일 추가"), self.batch_add_files), (t("폴더 추가"), self.batch_add_folder)):
            button = QPushButton(text); button.clicked.connect(callback); row.addWidget(button)
        self.batch_remove_button = QPushButton(t("제거")); self.batch_remove_button.setToolTip(t("선택한 파일을 목록에서 뺍니다. 원본은 그대로입니다."))
        self.batch_remove_button.clicked.connect(self.batch_remove); row.addWidget(self.batch_remove_button)
        box.addLayout(row)
        split.addWidget(left)

        center = QWidget(); box = QVBoxLayout(center); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(6)
        self.batch_preview = FitLabel(t("사진 파일이나 폴더를 여기에 끌어다 놓거나\n'파일 추가'를 누르세요."))
        self.batch_preview.setStyleSheet("background:#1b1b1b;border-radius:4px;color:#8a8a8a")
        box.addWidget(self.batch_preview, 1)
        row = QHBoxLayout(); self.batch_caption = QLabel(""); self.batch_caption.setStyleSheet("color:#9a9a9a"); self.batch_caption.setMinimumWidth(1)
        row.addWidget(self.batch_caption, 1)
        self.batch_detail_button = QPushButton(t("자세히 보정 →")); self.batch_detail_button.setProperty("primary", True)
        self.batch_detail_button.setToolTip(t("선택한 사진을 사진 보정 화면에서 한 장씩 손봅니다. 결과는 일괄 변환에 반영됩니다."))
        self.batch_detail_button.clicked.connect(self.batch_detail); row.addWidget(self.batch_detail_button)
        box.addLayout(row)
        split.addWidget(center)

        right = QWidget(); box = QVBoxLayout(right); box.setContentsMargins(4, 0, 4, 0); box.setSpacing(2)
        names = {"exposure": t("노출"), "contrast": t("대비"), "temperature": t("색온도"), "saturation": t("채도"), "sharpness": t("선명도")}
        self.batch_spins = {}
        for key in COMMON_KEYS[:5]:
            if key in ("contrast", "saturation"): spin = FactorSpin()
            else:
                spin = QDoubleSpinBox()
                low, high, step, decimals = {"exposure": (-5, 5, .1, 1), "temperature": (-100, 100, 1, 0), "sharpness": (0, 100, 1, 0)}[key]
                spin.setRange(low, high); spin.setSingleStep(step); spin.setDecimals(decimals)
            spin.setValue(COMMON_DEFAULTS[key]); self.batch_spins[key] = spin
        rows = [slider_row(names[key], self.batch_spins[key], lambda v, k=key: self.batch_drag(k, v)) for key in COMMON_KEYS[:5]]
        self.batch_curve = CurveEditor(); self.batch_curve.setMinimumHeight(180)
        self.batch_curve.dragging.connect(lambda points: self.batch_drag(self.batch_curve.key, points))
        self.batch_curve.edited.connect(lambda *_: self.batch_common_changed())
        curve_label = QLabel(t("톤 커브")); curve_label.setStyleSheet("color:#9a9a9a;padding-top:6px")
        rows += [curve_label, curve_panel(self.batch_curve)]
        for spin in self.batch_spins.values(): spin.valueChanged.connect(self.batch_common_changed)
        self.batch_auto = QCheckBox(t("자동 밝기 (어두운 RAW 밝게)")); self.batch_auto.setChecked(True)
        self.batch_auto.setToolTip(t("RAW 파일마다 밝기를 재서 어두우면 노출을 최대 +2 EV까지 올립니다."))
        self.batch_auto.toggled.connect(self.batch_common_changed); rows.append(self.batch_auto)
        reset = QPushButton(t("공통 보정 초기화")); reset.clicked.connect(self.batch_reset_common); rows.append(reset)
        fold_section(t("공통 보정"), rows, False, box)
        note = QLabel(t("'개별 보정' 사진은 자세히 보정한 값으로 변환됩니다.")); note.setWordWrap(True); note.setStyleSheet("color:#8a8a8a;padding:2px 0 8px 0")
        box.addWidget(note)
        fold_section(t("출력 설정"), [self._export_form()], False, box)
        box.addStretch()
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(right); scroll.setMinimumWidth(300); scroll.setFrameShape(QScrollArea.NoFrame)
        split.addWidget(scroll)
        split.setStretchFactor(0, 0); split.setStretchFactor(1, 1); split.setStretchFactor(2, 0); split.setSizes([300, 700, 320])

        row = QHBoxLayout(); row.setSpacing(8)
        self.batch_progress = QProgressBar(); self.batch_progress.setTextVisible(True); self.batch_progress.setAlignment(Qt.AlignCenter); self.batch_progress.setStyleSheet("QProgressBar::chunk{background:#D35400;}"); self.batch_progress.setFormat("%p%"); self.batch_progress.setValue(0)
        row.addWidget(self.batch_progress, 1)
        self.batch_message = QLabel(t("준비")); self.batch_message.setMinimumWidth(260); row.addWidget(self.batch_message)
        self.batch_start = QPushButton(t("변환 시작")); self.batch_start.setProperty("primary", True); self.batch_start.setMinimumWidth(120)
        self.batch_start.clicked.connect(self.batch_run); row.addWidget(self.batch_start)
        outer.addLayout(row)
        self.batch_preview_timer = QTimer(self); self.batch_preview_timer.setSingleShot(True); self.batch_preview_timer.setInterval(40)
        self.batch_preview_timer.timeout.connect(self._batch_launch_preview)
        self.update_format_rows()
        self.tabs.addTab(page, t("일괄 변환"))

    # ---------- state ----------
    def batch_state(self):
        return batch_of(self.project.state)

    def batch_change(self, batch):
        if batch == self.batch_state(): return
        state = deepcopy(self.project.state); state["ui"]["options"]["batch"] = batch
        self.project._change(state); self.update_title(); self.refresh_batch()

    def batch_items(self, selected_only=False):
        batch = self.batch_state()
        if not selected_only: return batch["items"]
        keys = {item.data(Qt.UserRole) for item in self.batch_list.selectedItems()}
        return [item for item in batch["items"] if (item["path"] or item["photo_id"]) in keys]

    def batch_current(self):
        current = self.batch_list.currentItem()
        if current is None: return None
        key = current.data(Qt.UserRole)
        return next((item for item in self.batch_state()["items"] if (item["path"] or item["photo_id"]) == key), None)

    def refresh_batch(self):
        if not hasattr(self, "batch_list"): return
        batch = self.batch_state(); t = lambda text: localize(text, self)
        self.loading_batch = True
        for key, spin in self.batch_spins.items():
            spin.setValue(batch["common"].get(key, COMMON_DEFAULTS[key]))  # signals on: the slider follows; loading_batch stops a write-back
        self.loading_batch = False
        self.batch_curve.set_curves(batch["common"])
        self.batch_auto.blockSignals(True); self.batch_auto.setChecked(batch["auto_bright"]); self.batch_auto.blockSignals(False)
        self.batch_folder.setText(batch["folder"] or ""); self.batch_folder.setToolTip(batch["folder"] or "")
        current = self.batch_list.currentItem(); current = current.data(Qt.UserRole) if current else None
        selected = {item.data(Qt.UserRole) for item in self.batch_list.selectedItems()}
        self.batch_list.blockSignals(True); self.batch_list.clear()
        photos = self.project.state["photos"]
        for entry in batch["items"]:
            key = entry["path"] or entry["photo_id"]
            name = output_name(self.project, entry)
            tags = []
            if entry["photo_id"] in photos: tags.append(t("개별 보정"))
            elif entry["path"] and not Path(entry["path"]).exists(): tags.append(t("원본 없음"))
            status = self.batch_status.get(key)
            if status: tags.append(t(status[0]))
            item = QListWidgetItem(name + ("\n" + " · ".join(tags) if tags else ""))
            item.setData(Qt.UserRole, key); item.setToolTip(entry["path"] or name if not status or not status[1] else status[1])
            if key in self.batch_icons: item.setIcon(self.batch_icons[key])
            self.batch_list.addItem(item)
            if key in selected: item.setSelected(True)
            if key == current: self.batch_list.setCurrentItem(item, QItemSelectionModel.NoUpdate if key in selected else QItemSelectionModel.ClearAndSelect)
        self.batch_list.blockSignals(False)
        if self.batch_list.currentItem() is None and self.batch_list.count(): self.batch_list.setCurrentRow(0)
        total = len(batch["items"]); linked = sum(1 for entry in batch["items"] if entry["photo_id"] in photos)
        self.batch_count.setText(t("파일 목록") + (f" · {total}" + (f" ({t('개별 보정')} {linked})" if linked else "") if total else ""))
        self.batch_update_buttons(); self.batch_request_preview(); self.batch_queue_thumbnails()

    def batch_update_buttons(self):
        if not hasattr(self, "batch_start"): return
        has, chosen = bool(self.batch_state()["items"]), bool(self.batch_list.selectedItems())
        running = self.batch_job is not None
        self.batch_detail_button.setEnabled(chosen and not running); self.batch_remove_button.setEnabled(chosen and not running)
        self.batch_start.setEnabled(has or running)

    # ---------- adding and removing ----------
    def batch_add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, localize("사진 추가", self), "", "Images (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.bmp *.cr2 *.cr3 *.nef *.arw *.dng *.orf *.rw2 *.raf)")
        if paths: self.batch_add_paths(paths)

    def batch_add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, localize("폴더 추가", self))
        if folder: self.batch_add_paths([folder])

    def batch_add_paths(self, paths):
        if self.batch_job is not None: return
        found = expand_paths(paths)
        if not found:
            self.batch_message.setText(localize("추가할 사진 파일이 없습니다.", self)); return
        before = len(self.batch_state()["items"])
        self.batch_change(add_items(self.batch_state(), found))
        added = len(self.batch_state()["items"]) - before
        self.batch_message.setText(localize("{0}개 추가", self).format(added))
        if self.tabs.currentIndex() != 0: self.tabs.setCurrentIndex(0)

    def batch_remove(self):
        keys = {item.data(Qt.UserRole) for item in self.batch_list.selectedItems()}
        if not keys: return
        batch = deepcopy(self.batch_state())
        batch["items"] = [item for item in batch["items"] if (item["path"] or item["photo_id"]) not in keys]
        self.batch_change(batch)

    def batch_unlink(self):
        keys = {item.data(Qt.UserRole) for item in self.batch_list.selectedItems()}
        batch = deepcopy(self.batch_state())
        for item in batch["items"]:
            if item["path"] in keys: item["photo_id"] = None
        self.batch_change(batch)

    def batch_menu(self, position):
        if not self.batch_list.itemAt(position) or self.batch_job is not None: return
        t = lambda text: localize(text, self); menu = QMenu(self)
        menu.addAction(t("자세히 보정"), self.batch_detail)
        if any(item["photo_id"] and item["path"] for item in self.batch_items(True)):
            menu.addAction(t("공통 보정으로 되돌리기"), self.batch_unlink)
        menu.addSeparator(); menu.addAction(t("목록에서 제거"), self.batch_remove)
        menu.exec_(self.batch_list.viewport().mapToGlobal(position))

    # ---------- common adjustments ----------
    def batch_common(self):
        values = {key: round(spin.value(), 4) for key, spin in self.batch_spins.items()}
        common = {key: value for key, value in values.items() if value != COMMON_DEFAULTS[key]}
        for key, curve in self.batch_curve.curves.items():
            points = [[round(x, 4), round(y, 4)] for x, y in curve]
            if any(x != y for x, y in points): common[key] = points
        return common

    def batch_common_changed(self, *_):
        if getattr(self, "loading_batch", False): return
        batch = deepcopy(self.batch_state()); batch["common"] = self.batch_common(); batch["auto_bright"] = self.batch_auto.isChecked()
        self.batch_drag_values = {}
        self.batch_change(batch)

    def batch_reset_common(self):
        batch = deepcopy(self.batch_state()); batch["common"] = {}; self.batch_change(batch)

    def batch_drag(self, key, value):
        if value is None: self.batch_drag_values.pop(key, None)
        else: self.batch_drag_values[key] = value
        self.batch_request_preview()

    def batch_pick_folder(self):
        folder = QFileDialog.getExistingDirectory(self, localize("저장 폴더", self))
        if folder: self.batch_set_folder(str(Path(folder).resolve()))

    def batch_set_folder(self, folder):
        if folder and (self.base.resolve() == Path(folder) or self.base.resolve() in Path(folder).parents):
            self.error(localize("작업 폴더 밖으로 출력하세요.", self)); return
        batch = deepcopy(self.batch_state()); batch["folder"] = folder; self.batch_change(batch)

    # ---------- preview and thumbnails ----------
    def batch_request_preview(self):
        # Throttle, not debounce: restarting on every drag step would only render once the mouse stops.
        if hasattr(self, "batch_preview_timer") and not self.batch_preview_timer.isActive(): self.batch_preview_timer.start()

    def _batch_launch_preview(self):
        if self.batch_preview_job is not None:
            self.batch_preview_again = True; return
        entry = self.batch_current(); t = lambda text: localize(text, self)
        if entry is None:
            self.batch_caption.setText("")
            self.batch_preview.show_text(t("사진 파일이나 폴더를 여기에 끌어다 놓거나\n'파일 추가'를 누르세요.")); return
        batch = deepcopy(self.batch_state())
        if self.batch_drag_values:
            batch["common"] = {**self.batch_common(), **self.batch_drag_values}
        linked = entry["photo_id"] in self.project.state["photos"]
        self.batch_caption.setText((entry["path"] or "") + ("  ·  " + t("자세히 보정한 사진: 공통 보정은 적용되지 않습니다") if linked else ""))
        if not linked and entry["path"] and not Path(entry["path"]).exists():
            self.batch_preview.show_text(t("원본 파일을 찾을 수 없습니다.")); return
        project = Project(self.project.root, self.project.state); side = max(400, min(1600, max(self.batch_preview.width(), self.batch_preview.height())))
        from ui.studio_window import StudioJob
        self.batch_preview_token += 1; token = self.batch_preview_token
        renderer = self.batch_renderer = getattr(self, "batch_renderer", None) or BatchRenderer()  # keeps the decoded original; previews run one at a time
        def run(cancelled, progress):
            return to_pixels(renderer.render(project, batch, entry, side, cancelled), 8)
        job = StudioJob(run, self); self.batch_preview_job = job; self.jobs.append(job)
        job.result.connect(lambda pixels: token == self.batch_preview_token and self.batch_preview.show_pixmap(pixmap_of(pixels)))
        job.failed.connect(lambda message: self.batch_preview.show_text(localize(message, self)))
        def finished():
            self.batch_preview_job = None; self.jobs.remove(job); job.deleteLater()
            if self.batch_preview_again: self.batch_preview_again = False; self._batch_launch_preview()
        job.finished.connect(finished); job.start()

    def batch_queue_thumbnails(self):
        if getattr(self, "batch_thumb_job", None): return
        entries = [item for item in self.batch_state()["items"] if item["path"] and item["path"] not in self.batch_icons
                   and item["path"] not in self.batch_thumb_failed and Path(item["path"]).exists()][:24]
        if not entries: return
        from core.render_io import decode_photo
        from ui.studio_window import StudioJob
        def run(cancelled, progress):
            done = []
            for item in entries:
                if cancelled(): break
                try: done.append((item["path"], to_pixels(decode_photo(item["path"], max_side=128, fast=True), 8)))
                except Exception: done.append((item["path"], None))
            return done
        job = StudioJob(run, self); self.batch_thumb_job = job; self.jobs.append(job)
        def display(done):
            for key, pixels in done:
                if pixels is None: self.batch_thumb_failed.add(key); continue
                icon = self.batch_icons[key] = QIcon(pixmap_of(pixels).scaled(64, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                for index in range(self.batch_list.count()):
                    if self.batch_list.item(index).data(Qt.UserRole) == key: self.batch_list.item(index).setIcon(icon)
        def finished():
            self.batch_thumb_job = None; self.jobs.remove(job); job.deleteLater()
            if not job.cancel.is_set(): self.batch_queue_thumbnails()
        job.result.connect(display); job.finished.connect(finished); job.start()

    # ---------- detailed edit ----------
    def batch_detail(self):
        if self.batch_job is not None or self.io_busy: return
        entries = self.batch_items(True) or ([self.batch_current()] if self.batch_current() else [])
        if not entries: return
        photos = self.project.state["photos"]
        missing = [entry for entry in entries if entry["photo_id"] not in photos and not (entry["path"] and Path(entry["path"]).exists())]
        if missing:
            self.error(localize("원본 파일을 찾을 수 없습니다.", self) + "\n" + "\n".join(entry["path"] or "" for entry in missing[:3])); return
        todo = [entry["path"] for entry in entries if entry["photo_id"] not in photos]
        first = entries[0]
        if not todo:
            self.batch_open_photo(first["photo_id"]); return
        batch = deepcopy(self.batch_state()); staged = Project(self.project.root, self.project.state)
        def run(cancelled, progress):
            renderer, ids = BatchRenderer(), []
            for i, path in enumerate(todo):
                if cancelled(): raise RenderCancelled()
                progress(i, f"{i+1}/{len(todo)} · {Path(path).name}")
                edit = renderer.starting_edit(batch, path)
                key = staged.import_photo(path, engine_version="linear-v1"); staged._undo.clear()
                staged.state["ui"].setdefault("photo_names", {})[key] = Path(path).name
                if edit: staged.set_adjustments(key, edit); staged._undo.clear()
                ids.append(key)
            state = staged.state
            state["ui"]["options"]["batch"] = add_items(batch, todo, ids)
            return state, dict(zip(todo, ids))
        def done(result):
            state, linked = result
            self.input_paths.update(linked)
            self.project._change(state)
            key = first["photo_id"] if first["photo_id"] in state["photos"] else linked[first["path"]]
            self.batch_open_photo(key)
        self.run_io(localize("자세히 보정할 사진 준비 중", self), run, done)

    def batch_open_photo(self, key):
        self.photo_id = key; self.refresh(); self.tabs.setCurrentIndex(1)

    def back_to_batch(self):
        self.tabs.setCurrentIndex(0)
        key = self.photo_id
        for index in range(self.batch_list.count()):
            entry = next((item for item in self.batch_state()["items"] if (item["path"] or item["photo_id"]) == self.batch_list.item(index).data(Qt.UserRole)), None)
            if entry and entry["photo_id"] == key: self.batch_list.setCurrentRow(index); break
        self.batch_request_preview()

    # ---------- running ----------
    def batch_run(self):
        if self.batch_job is not None:
            self.batch_job.cancel.set(); self.batch_message.setText(localize("취소하는 중…", self)); return
        if self.io_busy: return
        batch = deepcopy(self.batch_state()); items = batch["items"]
        if not items: return
        suffix = self.suffix.text()
        if any(c in suffix for c in '\\/:*?"<>|'): self.error(localize("잘못된 이름 접미사입니다.", self)); return
        options = self.export_options(); ext = EXTENSIONS[options["format"]]
        snapshot = Project(self.project.root, self.project.state)
        protected = self.protected() + [Path(item["path"]) for item in items if item["path"]]
        from ui.studio_window import StudioJob
        def run(cancelled, progress):
            renderer, results = BatchRenderer(), {}
            for i, item in enumerate(items):
                if cancelled(): break
                key = item["path"] or item["photo_id"]; name = output_name(snapshot, item)
                progress(i, name)
                try:
                    linked = item["photo_id"] in snapshot.state["photos"]
                    if not linked and not Path(item["path"]).exists(): raise ValueError("원본 파일을 찾을 수 없습니다.")
                    folder = Path(batch["folder"]) if batch["folder"] else Path(item["path"]).parent if item["path"] else None
                    if folder is None: raise ValueError("저장 폴더를 지정하세요.")
                    frame = renderer.render(snapshot, batch, item, cancelled=cancelled)
                    if cancelled(): break
                    source = item["path"] if item["path"] and Path(item["path"]).exists() else None
                    saved = export_image(frame, folder/(Path(name).stem + suffix + ext), source=source, protected_inputs=protected,
                                         protected_hashes=snapshot.state["assets"], **options)
                    results[key] = ("완료", "") if saved is not None else ("건너뜀", "")
                except RenderCancelled: break
                except Exception as error: results[key] = ("오류", f"{name}: {localize(str(error), self)}")
            progress(len(items), "")
            return results, cancelled()
        job = self.batch_job = StudioJob(run, self); self.jobs.append(job)
        self.batch_status = {}; self.batch_started = time.monotonic()
        self.batch_progress.setRange(0, len(items)); self.batch_progress.setValue(0)
        self.batch_start.setText(localize("취소", self)); self.batch_set_running(True)
        def step(index, name):
            self.batch_progress.setValue(index)
            if not name: return
            elapsed = time.monotonic() - self.batch_started
            eta = "" if index == 0 else " · " + localize("남은 시간", self) + " " + time.strftime("%M:%S", time.gmtime(elapsed/index*(len(items)-index)))
            self.batch_message.setText(f"{index+1}/{len(items)} · {name}{eta}")
        job.progress.connect(step)
        outcome = []
        job.result.connect(outcome.append); job.failed.connect(self.error)
        def finished():
            self.batch_job = None; self.jobs.remove(job); job.deleteLater()
            self.batch_start.setText(localize("변환 시작", self)); self.batch_set_running(False)
            if outcome:
                results, cancelled = outcome[0]; self.batch_status = results
                counts = [sum(1 for value in results.values() if value[0] == kind) for kind in ("완료", "건너뜀", "오류")]
                self.batch_message.setText(self.export_summary(*counts, cancelled))
                failures = [value[1] for value in results.values() if value[0] == "오류"]
                if failures: self.batch_message.setToolTip("\n".join(localize(message, self) for message in failures[:10]))
            self.refresh_batch()
        job.finished.connect(finished); job.start()

    def batch_set_running(self, running):
        self.io_busy = running
        self.batch_split.setEnabled(not running)
        for action in self.actions(): action.setEnabled(not running)
        if hasattr(self, "workspace_choice"): self.workspace_choice.setEnabled(not running)
        self.batch_update_buttons()
        if not running: self.update_readiness()
