"""Batch list: original files converted in place, a few of them linked to a project photo for detailed edits.

Stored in project state at ui.options.batch:
  items       [{"path": absolute path or None, "photo_id": project photo or None}]
  common      edit applied to every item that has no project photo of its own
  auto_bright brighten dark RAW files by measuring them (added to the common exposure)
  folder      output folder, or None to write next to each original
"""
from __future__ import annotations

import math
from copy import deepcopy
from pathlib import Path

import numpy as np

from core.edit_spec import validate_edit
from core.image_io import RAW_EXTS

SUPPORTED = RAW_EXTS | {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}
COMMON_KEYS = ("exposure", "contrast", "temperature", "saturation", "sharpness", "curve", "curve_r", "curve_g", "curve_b")


def default_batch():
    return {"items": [], "common": {}, "auto_bright": True, "folder": None}


def batch_of(state):
    return state["ui"]["options"].get("batch") or default_batch()


def validate_batch(batch, photos):
    if type(batch) is not dict or set(batch) != {"items", "common", "auto_bright", "folder"}:
        raise ValueError("일괄 변환 목록이 잘못되었습니다.")
    if type(batch["items"]) is not list or len(batch["items"]) > 100000 or type(batch["auto_bright"]) is not bool:
        raise ValueError("일괄 변환 목록이 잘못되었습니다.")
    if batch["folder"] is not None and (type(batch["folder"]) is not str or not batch["folder"]):
        raise ValueError("출력 폴더가 잘못되었습니다.")
    validate_edit(batch["common"])
    if set(batch["common"]) - set(COMMON_KEYS):
        raise ValueError("공통 보정 항목이 잘못되었습니다.")
    seen = set()
    for item in batch["items"]:
        if type(item) is not dict or set(item) != {"path", "photo_id"}:
            raise ValueError("일괄 변환 항목이 잘못되었습니다.")
        if item["path"] is not None and (type(item["path"]) is not str or not item["path"]):
            raise ValueError("일괄 변환 항목이 잘못되었습니다.")
        if item["photo_id"] is not None and item["photo_id"] not in photos:
            raise ValueError("일괄 변환 항목의 사진이 없습니다.")
        if item["path"] is None and item["photo_id"] is None:
            raise ValueError("일괄 변환 항목이 비어 있습니다.")
        key = item["path"] or item["photo_id"]
        if key in seen:
            raise ValueError("일괄 변환 항목이 중복되었습니다.")
        seen.add(key)


def forget_photos(state, keys):
    """Unlink removed project photos from the batch list; items without an original file go with them."""
    batch = state["ui"]["options"].get("batch")
    if not batch: return
    items = []
    for item in batch["items"]:
        if item["photo_id"] in keys:
            if not item["path"]: continue
            item = dict(item, photo_id=None)
        items.append(item)
    batch["items"] = items


def expand_paths(paths):
    """Files as given plus supported images inside given folders (not recursive), in name order."""
    found = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            found.extend(sorted((p for p in path.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED), key=lambda p: p.name.lower()))
        elif path.is_file() and path.suffix.lower() in SUPPORTED:
            found.append(path)
    return [str(p.resolve()) for p in found]


def add_items(batch, paths, photo_ids=None):
    batch = deepcopy(batch)
    known = {item["path"] for item in batch["items"] if item["path"]}
    for i, path in enumerate(paths):
        linked = photo_ids[i] if photo_ids else None
        if path in known:
            if linked:
                next(item for item in batch["items"] if item["path"] == path)["photo_id"] = linked
            continue
        known.add(path); batch["items"].append({"path": path, "photo_id": linked})
    return batch


def auto_exposure(frame):
    """EV that lifts a dark linear image toward middle grey; never darkens, at most +2 EV."""
    rgb = frame.rgb
    luminance = rgb[..., 0]*.2126 + rgb[..., 1]*.7152 + rgb[..., 2]*.0722
    if frame.alpha is not None:
        luminance = luminance[frame.alpha > .5]
    if luminance.size == 0:
        return 0.
    # Median and 99th percentile together: lift the mid-tones without clipping the brightest detail.
    median = float(np.median(luminance)); bright = float(np.percentile(luminance, 99))
    if median <= 1e-6 or bright <= 1e-6:
        return 0.
    ev = min(math.log2(.18/median), math.log2(.95/bright), 2.)
    return round(max(0., ev), 2)


class BatchRenderer:
    """Renders batch items: linked ones through the project, the rest straight from their original files."""

    def __init__(self):
        from core.studio_render import PhotoRenderer
        self.photos = PhotoRenderer()
        self.measured = {}
        self.decoded = None  # (path, max_side, frame): the last original, so a drag re-renders without re-decoding

    def exposure_boost(self, path):
        if path not in self.measured:
            from core.render_io import decode_photo
            self.measured[path] = auto_exposure(decode_photo(path, max_side=512, fast=True)) if Path(path).suffix.lower() in RAW_EXTS else 0.
        return self.measured[path]

    def starting_edit(self, batch, path):
        """The common edit as it applies to this file, including the automatic brightening."""
        edit = deepcopy(batch["common"])
        if batch["auto_bright"] and path:
            boost = self.exposure_boost(path)
            if boost:
                edit["exposure"] = round(max(-10., min(10., edit.get("exposure", 0.) + boost)), 2)
        return edit

    def render(self, project, batch, item, max_side=None, cancelled=None):
        from core.render_io import decode_photo
        from core.studio_render import apply_edit
        if item["photo_id"] and item["photo_id"] in project.state["photos"]:
            return self.photos.photo(project, item["photo_id"], max_side, cancelled)
        key = (item["path"], max_side)
        if not self.decoded or self.decoded[:2] != key:
            self.decoded = (*key, decode_photo(item["path"], max_side=max_side, fast=bool(max_side)))
        return apply_edit(self.decoded[2], self.starting_edit(batch, item["path"]), cancelled)


def output_name(project, item):
    if item["path"]:
        return Path(item["path"]).name
    photo = project.state["photos"][item["photo_id"]]
    return project.state["ui"].get("photo_names", {}).get(item["photo_id"], project.state["assets"][photo["asset_id"]]["name"])
