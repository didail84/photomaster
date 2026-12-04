"""Chargement asynchrone des miniatures avec cache mémoire."""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Qt
from PySide6.QtGui import QImage, QPixmap


def pil_to_qimage(img) -> QImage:
    img = img.convert("RGB")
    data = img.tobytes("raw", "RGB")
    qi = QImage(data, img.size[0], img.size[1], img.size[0] * 3, QImage.Format_RGB888)
    return qi.copy()


class _Bridge(QObject):
    loaded = Signal(str, QImage)


class _Job(QRunnable):
    def __init__(self, key: str, path: str, bridge: _Bridge, max_side: int):
        super().__init__()
        self.key, self.path, self.bridge, self.max_side = key, path, bridge, max_side

    def run(self):
        img = QImage(self.path)
        if not img.isNull() and max(img.width(), img.height()) > self.max_side:
            img = img.scaled(self.max_side, self.max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.bridge.loaded.emit(self.key, img)


class ThumbCache(QObject):
    """Cache LRU de QPixmap ; émet `ready(key)` quand une image demandée est prête."""
    ready = Signal(str)

    def __init__(self, capacity: int = 4000, max_side: int = 400, parent=None):
        super().__init__(parent)
        self.capacity = capacity
        self.max_side = max_side
        self._cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._pending: set[str] = set()
        self._failed: set[str] = set()
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(4)
        self._bridge = _Bridge()
        self._bridge.loaded.connect(self._on_loaded)

    def get(self, key: str, path: str) -> QPixmap | None:
        pm = self._cache.get(key)
        if pm is not None:
            self._cache.move_to_end(key)
            return pm
        if key not in self._pending and key not in self._failed:
            self._pending.add(key)
            self._pool.start(_Job(key, path, self._bridge, self.max_side))
        return None

    def invalidate(self, key: str | None = None):
        if key is None:
            self._cache.clear()
            self._failed.clear()
        else:
            self._cache.pop(key, None)
            self._failed.discard(key)

    def clear_failed(self):
        self._failed.clear()

    def _on_loaded(self, key: str, img: QImage):
        self._pending.discard(key)
        if img.isNull():
            self._failed.add(key)
            return
        self._cache[key] = QPixmap.fromImage(img)
        while len(self._cache) > self.capacity:
            self._cache.popitem(last=False)
        self.ready.emit(key)
