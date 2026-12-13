"""Regenerate every app icon file from assets/icon.svg (anvil and hammer, 2026-12-13).

Run from the project root: venv/Scripts/python.exe assets/convert_icon.py
Writes icon_source.png.png (1024 px), icon.ico (16-256 px), icon.icns and logo.png (256 px).
"""
import io
import sys
from pathlib import Path

import PyQt5
from PIL import Image
from PyQt5.QtCore import QCoreApplication, QBuffer, Qt
from PyQt5.QtGui import QGuiApplication, QImage, QPainter
from PyQt5.QtSvg import QSvgRenderer

HERE = Path(__file__).resolve().parent
QCoreApplication.addLibraryPath(str(Path(PyQt5.__file__).parent / "Qt5/plugins"))


def render(size):
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(str(HERE / "icon.svg")).render(painter)
    painter.end()
    buffer = QBuffer()
    buffer.open(QBuffer.ReadWrite)
    image.save(buffer, "PNG")
    return Image.open(io.BytesIO(bytes(buffer.data()))).convert("RGBA")


if __name__ == "__main__":
    app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
    big = render(1024)
    big.save(HERE / "icon_source.png.png")
    render(256).save(HERE / "logo.png")
    # Pillow's ICO writer downsamples one image; build the file from per-size vector renders instead.
    sizes = [16, 24, 32, 48, 64, 128, 256]
    frames = []
    for s in sizes:
        buf = io.BytesIO(); render(s).save(buf, format="PNG"); frames.append((s, buf.getvalue()))
    import struct
    offset = 6 + 16 * len(frames)
    header, entries, data = struct.pack("<HHH", 0, 1, len(frames)), b"", b""
    for s, png in frames:
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(png), offset)
        data += png; offset += len(png)
    (HERE / "icon.ico").write_bytes(header + entries + data)
    big.save(HERE / "icon.icns", format="ICNS")
    for name in ("icon_source.png.png", "logo.png", "icon.ico", "icon.icns"):
        print(name, (HERE / name).stat().st_size, "bytes")
