"""Grille de miniatures (modèle / délégué / vue) — rapide même avec des dizaines de milliers de photos."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate, QApplication

IdRole = Qt.UserRole + 1


class PhotoModel(QAbstractListModel):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.ids: list[int] = []
        self.scores: dict = {}
        self.info: dict[int, tuple] = {}
        self._row_of: dict[int, int] = {}
        ctx.thumbs.ready.connect(self._thumb_ready)

    def set_ids(self, ids, scores=None):
        self.beginResetModel()
        self.ids = list(ids)
        self.scores = scores or {}
        self._row_of = {pid: i for i, pid in enumerate(self.ids)}
        self.reload_info()
        self.endResetModel()

    def reload_info(self):
        self.info = {}
        if not self.ctx.lib or not self.ids:
            return
        rows = self.ctx.lib.db.q("""SELECT id, filename, favorite, rating, taken_at, phase, note, chantier_id,
                                          is_rejected, error, media_type, duration, is_drone,
                                          (SELECT 1 FROM annotations a WHERE a.photo_id=photos.id) AS annotated,
                                          geo_source, source, copy_of, is_pano,
                                          (SELECT 1 FROM edits e WHERE e.photo_id=photos.id) AS edited,
                                          integrity FROM photos""")
        want = self._row_of
        for r in rows:
            if r[0] in want:
                self.info[r[0]] = tuple(r)

    def refresh_rows(self, ids=None):
        self.reload_info()
        if not self.ids:
            return
        self.dataChanged.emit(self.index(0), self.index(len(self.ids) - 1))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.ids)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        pid = self.ids[index.row()]
        if role == IdRole:
            return pid
        info = self.info.get(pid)
        if role == Qt.DisplayRole:
            return info[1] if info else str(pid)
        if role == Qt.ToolTipRole and info:
            d = ""
            if info[4]:
                d = datetime.fromisoformat(info[4]).strftime("%d/%m/%Y %H:%M")
            tip = f"{info[1]}\n{d}"
            if info[6]:
                tip += f"\n📝 {info[6]}"
            if info[9]:
                tip += f"\n⚠️ {info[9]}"
            if len(info) > 15 and info[15]:
                from ..sources import label
                tip += f"\n{label(info[15])}"
            if len(info) > 16 and info[16]:
                tip += "\n♊ Copie : l'original est dans la bibliothèque"
            if len(info) > 19 and info[19] and not str(info[19]).startswith("ok"):
                tip += f"\n⚠️ Fichier {str(info[19]).split('|')[0]}"
            return tip
        return None

    def _thumb_ready(self, key: str):
        try:
            pid = int(key)
        except ValueError:
            return
        row = self._row_of.get(pid)
        if row is not None:
            idx = self.index(row)
            self.dataChanged.emit(idx, idx, [Qt.DecorationRole])


class PhotoDelegate(QStyledItemDelegate):
    def __init__(self, ctx, model: PhotoModel, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.model = model
        self.size = int(ctx.app_settings.get("thumb_size", 170))

    def sizeHint(self, option, index):
        return QSize(self.size + 12, int(self.size * 0.82) + 12)

    def paint(self, p: QPainter, option, index):
        pid = index.data(IdRole)
        r = option.rect.adjusted(4, 4, -4, -4)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        selected = bool(option.state & QStyle.State_Selected)
        pal = option.palette
        if selected:
            p.setPen(Qt.NoPen)
            p.setBrush(pal.highlight())
            p.drawRoundedRect(option.rect.adjusted(1, 1, -1, -1), 8, 8)
        lib = self.ctx.lib
        pm = self.ctx.thumbs.get(str(pid), str(lib.thumb_path(pid))) if lib else None
        inner = r.adjusted(3, 3, -3, -3)
        info = self.model.info.get(pid)
        if pm is not None and not pm.isNull():
            s = pm.size().scaled(inner.size(), Qt.KeepAspectRatio)
            tr = QRect(0, 0, s.width(), s.height())
            tr.moveCenter(inner.center())
            path = QPainterPath()
            path.addRoundedRect(tr, 5, 5)
            p.setClipPath(path)
            p.drawPixmap(tr, pm)
            p.setClipping(False)
        else:
            tr = QRect(0, 0, inner.width(), int(inner.width() * 2 / 3))
            tr.moveCenter(inner.center())
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(128, 128, 128, 50))
            p.drawRoundedRect(tr, 5, 5)
            p.setPen(pal.placeholderText().color())
            p.drawText(tr.adjusted(4, 4, -4, -4), Qt.AlignCenter | Qt.TextWordWrap,
                       (("⚠️ " if info and info[9] else "") + info[1]) if info else "…")
        f = QFont(p.font())
        f.setPointSizeF(max(8.0, f.pointSizeF() - 1))
        p.setFont(f)
        # badges, posés sur l'image elle-même
        x = tr.left() + 4
        top = tr.top() + 4
        bottom = tr.bottom() - 23
        if info and info[2]:
            self._badge(p, QRect(x, top, 22, 20), "★", QColor("#f5b301"))
            x += 26
        if info and info[5]:
            self._badge(p, QRect(x, top, 62, 20), info[5], QColor(46, 125, 91, 220))
        if info and info[6]:
            self._badge(p, QRect(tr.left() + 4, bottom, 22, 20), "✎", QColor(0, 0, 0, 150))
        score = self.model.scores.get(pid)
        if score is not None:
            pct = f"{max(0, min(100, round(score * 100)))} %"
            self._badge(p, QRect(tr.right() - 52, top, 48, 20), pct, QColor(25, 118, 210, 230))
        # vidéo, annotation, drone
        if info and info[10] == "video":
            from ..media import fmt_duration
            txt = "▶ " + fmt_duration(info[11])
            self._badge(p, QRect(tr.center().x() - 34, tr.center().y() - 12, 68, 24), txt, QColor(0, 0, 0, 170))
        tags = []
        if info and info[13]:
            tags.append("✏")
        if info and info[12]:
            tags.append("🚁")
        if info and info[17]:
            tags.append("360")
        if info and info[18]:
            tags.append("🎨")
        if info and info[16]:
            tags.append("♊")
        elif info and info[15] in ("whatsapp", "messagerie", "capture"):
            tags.append({"whatsapp": "WA", "messagerie": "💬", "capture": "🖥"}[info[15]])
        if info and info[19] and not str(info[19]).startswith("ok"):
            tags.append("⚠")
        bx = tr.left() + (30 if info and info[6] else 4)
        for t in tags:
            wd = 34 if len(t) > 2 else 24
            col = {"✏": QColor(229, 57, 53, 210), "WA": QColor(37, 211, 102, 220), "♊": QColor(255, 143, 0, 220),
                   "⚠": QColor(211, 47, 47, 230)}.get(t, QColor(0, 0, 0, 150))
            self._badge(p, QRect(bx, bottom, wd, 20), t, col)
            bx += wd + 4
        if info and info[3]:
            wr = 11 * info[3] + 10
            self._badge(p, QRect(tr.right() - wr - 3, bottom, wr, 20),
                        "★" * info[3], QColor(0, 0, 0, 150), fg=QColor("#f5b301"))
        p.restore()

    @staticmethod
    def _badge(p, rect, text, bg, fg=QColor("white")):
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, 9, 9)
        p.setPen(QPen(fg))
        p.drawText(rect, Qt.AlignCenter, text)


class PhotoGrid(QListView):
    open_photo = Signal(int)
    context_menu = Signal(object)          # QPoint global

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.model_ = PhotoModel(ctx, self)
        self.setModel(self.model_)
        self.delegate = PhotoDelegate(ctx, self.model_, self)
        self.setItemDelegate(self.delegate)
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSpacing(2)
        self.setLayoutMode(QListView.Batched)
        self.setBatchSize(400)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(30)
        self.doubleClicked.connect(lambda idx: self.open_photo.emit(idx.data(IdRole)))
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: self.context_menu.emit(self.viewport().mapToGlobal(pos)))
        self.set_thumb_size(self.delegate.size)

    def set_thumb_size(self, size: int):
        self.delegate.size = size
        self.setGridSize(QSize(size + 12, int(size * 0.82) + 12))
        self.model_.layoutChanged.emit()

    def set_ids(self, ids, scores=None):
        self.model_.set_ids(ids, scores)

    def selected_ids(self) -> list[int]:
        rows = sorted(i.row() for i in self.selectionModel().selectedIndexes())
        return [self.model_.ids[r] for r in rows]

    def current_id(self) -> int | None:
        idx = self.currentIndex()
        return idx.data(IdRole) if idx.isValid() else None

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            pid = self.current_id()
            if pid is not None:
                self.open_photo.emit(pid)
                return
        super().keyPressEvent(e)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            step = 20 if e.angleDelta().y() > 0 else -20
            size = max(90, min(400, self.delegate.size + step))
            self.set_thumb_size(size)
            self.ctx.app_settings["thumb_size"] = size
            return
        super().wheelEvent(e)
