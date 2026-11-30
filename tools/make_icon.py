"""生成应用图标：源是这几十行绘图代码，产物入库（`axonops/assets/icon.png` / `icon.ico`）。

改图标就改这里再跑一遍，不要手改产物：
`QT_QPA_PLATFORM=offscreen .venv/bin/python tools/make_icon.py`
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "axonops" / "assets"


def render(size: int):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # 底：深墨蓝圆角方块（和界面侧边栏同色系）
    radius = size * 0.22
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#1d2b36"))
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)

    # 一道终端提示符般的折线：从左上到右下的「>」
    pen = QPen(QColor("#4fd1c5"))
    pen.setWidthF(size * 0.07)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    path = QPainterPath()
    path.moveTo(QPointF(size * 0.22, size * 0.30))
    path.lineTo(QPointF(size * 0.44, size * 0.50))
    path.lineTo(QPointF(size * 0.22, size * 0.70))
    painter.drawPath(path)

    # 光标横线：留痕的那一笔
    pen.setColor(QColor("#e8e1d0"))
    pen.setWidthF(size * 0.06)
    painter.setPen(pen)
    painter.drawLine(QPointF(size * 0.54, size * 0.70), QPointF(size * 0.78, size * 0.70))

    painter.end()
    return image


def write_png(image, path: Path) -> None:
    if not image.save(str(path), "PNG"):
        raise SystemExit(f"写不出 {path}")


def write_ico(png_bytes: bytes, path: Path, size: int) -> None:
    """写一个只含一张 PNG 的 ICO（Vista 起合法；不用 Pillow）。"""
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack(
        "<BBBBHHII",
        0 if size >= 256 else size,
        0 if size >= 256 else size,
        0,
        0,
        1,
        32,
        len(png_bytes),
        22,
    )
    path.write_bytes(header + entry + png_bytes)


def main() -> int:
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)
    ASSETS.mkdir(parents=True, exist_ok=True)
    big = render(256)
    write_png(big, ASSETS / "icon.png")
    write_png(render(64), ASSETS / "icon-64.png")
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
        tmp = Path(handle.name)
    write_png(big, tmp)
    write_ico(tmp.read_bytes(), ASSETS / "icon.ico", 256)
    tmp.unlink(missing_ok=True)
    print("wrote", ASSETS / "icon.png", ASSETS / "icon.ico")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
