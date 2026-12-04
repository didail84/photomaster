"""Plans de chantier : importer un plan (image ou PDF), y épingler photos et réserves."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMimeData, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QDrag, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QGraphicsItem, QGraphicsPixmapItem,
                               QGraphicsScene, QGraphicsView, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget)

from .. import plans

MIME = "application/x-photomaster-photo"


class PinItem(QGraphicsItem):
    def __init__(self, view, kind, ident, label, color, r):
        super().__init__()
        self.view, self.kind, self.ident, self.label, self.color, self.r = view, kind, ident, label, color, r
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable)
        self.setCursor(Qt.OpenHandCursor)
        self.setZValue(10)

    def boundingRect(self):
        w = self.r * (1.5 if self.kind == "reserve" else 1.0)
        return QRectF(-w - 3, -self.r - 3, 2 * w + 6, 2 * self.r + 6)

    def paint(self, p, opt, w=None):
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("white"), max(2, self.r / 5)))
        p.setBrush(QColor(self.color))
        if self.kind == "reserve":
            p.drawRoundedRect(QRectF(-self.r * 1.5, -self.r, self.r * 3, self.r * 2), self.r / 2, self.r / 2)
        else:
            p.drawEllipse(QPointF(0, 0), self.r, self.r)
        if self.isSelected():
            p.setPen(QPen(QColor("#ffd600"), 3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(0, 0), self.r * 1.6, self.r * 1.6)
        f = QFont()
        f.setBold(True)
        f.setPixelSize(int(self.r * 1.1))
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(self.boundingRect(), Qt.AlignCenter, self.label)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self.view.pin_moved(self)

    def mouseDoubleClickEvent(self, e):
        self.view.pin_activated(self)


class PlanCanvas(QGraphicsView):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor("#e9ecef"))
        self.setAcceptDrops(True)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.item = None
        self.place_callback = None

    def load(self, path: str):
        self.scene().clear()
        pm = QPixmap(path)
        self.item = QGraphicsPixmapItem(pm)
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().addItem(self.item)
        self.scene().setSceneRect(QRectF(pm.rect()))
        self.fitInView(self.item, Qt.KeepAspectRatio)

    def clear_plan(self):
        self.scene().clear()
        self.item = None

    def wheelEvent(self, e):
        f = 1.2 if e.angleDelta().y() > 0 else 1 / 1.2
        self.scale(f, f)

    def rel(self, pos) -> tuple[float, float] | None:
        if not self.item:
            return None
        p = self.mapToScene(pos)
        pm = self.item.pixmap()
        x, y = p.x() / pm.width(), p.y() / pm.height()
        if 0 <= x <= 1 and 0 <= y <= 1:
            return x, y
        return None

    def mousePressEvent(self, e):
        if self.place_callback and e.button() == Qt.LeftButton:
            r = self.rel(e.position().toPoint())
            if r:
                cb, self.place_callback = self.place_callback, None
                self.viewport().setCursor(Qt.ArrowCursor)
                cb(*r)
                return
        super().mousePressEvent(e)

    def contextMenuEvent(self, e):
        it = self.itemAt(e.pos())
        if isinstance(it, PinItem):
            self.owner.pin_menu(it, e.globalPos())

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dropEvent(self, e):
        r = self.rel(e.position().toPoint())
        if r and e.mimeData().hasFormat(MIME):
            ids = [int(x) for x in bytes(e.mimeData().data(MIME)).decode().split(",") if x]
            self.owner.drop_photos(ids, r)
            e.acceptProposedAction()

    def pin_moved(self, pin):
        r = self.rel(self.mapFromScene(pin.pos()))
        if r:
            self.owner.pin_moved(pin, r)

    def pin_activated(self, pin):
        self.owner.pin_activated(pin)


class PhotoList(QListWidget):
    def __init__(self):
        super().__init__()
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(96, 72))
        self.setGridSize(QSize(108, 100))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragEnabled(True)
        self.setWordWrap(True)

    def startDrag(self, actions):
        ids = [str(it.data(Qt.UserRole)) for it in self.selectedItems()]
        if not ids:
            return
        md = QMimeData()
        md.setData(MIME, ",".join(ids).encode())
        drag = QDrag(self)
        drag.setMimeData(md)
        it = self.selectedItems()[0]
        drag.setPixmap(it.icon().pixmap(64, 48))
        drag.exec(Qt.CopyAction)


class PlansWidget(QWidget):
    open_photo = Signal(int, list)
    changed = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.cid = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.setMinimumWidth(220)
        self.combo.currentIndexChanged.connect(self.load_plan)
        bar.addWidget(QLabel("Plan :"))
        bar.addWidget(self.combo)
        for txt, fn in (("Importer un plan (image ou PDF)…", self.import_plan), ("Renommer", self.rename),
                        ("Supprimer", self.delete), ("Placer la sélection d'un clic", self.place_mode),
                        ("Exporter l'image…", self.export), ("Ajuster", self.fit)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        v.addLayout(bar)
        split = QSplitter()
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        tip = QLabel("Glissez des photos sur le plan.\nBleu = photo · rouge / vert = réserve.\n"
                     "Double-clic sur une pastille = ouvrir ; clic droit = retirer ; glisser = déplacer.")
        tip.setWordWrap(True)
        tip.setObjectName("understood")
        lv.addWidget(tip)
        self.photos = PhotoList()
        self.photos.itemDoubleClicked.connect(lambda it: self.open_photo.emit(it.data(Qt.UserRole), self._ids))
        lv.addWidget(self.photos)
        split.addWidget(left)
        self.canvas = PlanCanvas(self)
        split.addWidget(self.canvas)
        split.setSizes([260, 900])
        v.addWidget(split, 1)
        self._ids = []

    @property
    def db(self):
        return self.ctx.lib.db

    def set_chantier(self, cid):
        self.cid = cid
        self.combo.blockSignals(True)
        self.combo.clear()
        if cid:
            for r in self.db.q("SELECT id, name FROM plans WHERE chantier_id=? ORDER BY id", (cid,)):
                self.combo.addItem(r["name"], r["id"])
        self.combo.blockSignals(False)
        self.photos.clear()
        self._ids = []
        if cid:
            self._ids = [r[0] for r in self.db.q("""SELECT id FROM photos WHERE chantier_id=? AND missing=0
                                                   AND is_rejected=0 ORDER BY taken_ts""", (cid,))]
            for n, pid in enumerate(self._ids, start=1):
                it = QListWidgetItem(QIcon(str(self.ctx.lib.thumb_path(pid))), str(n))
                it.setData(Qt.UserRole, pid)
                self.photos.addItem(it)
        self.load_plan()

    def plan_id(self):
        return self.combo.currentData()

    def load_plan(self):
        pid = self.plan_id()
        if not pid:
            self.canvas.clear_plan()
            return
        row = self.db.q1("SELECT * FROM plans WHERE id=?", (pid,))
        if not row or not row["path"] or not Path(row["path"]).exists():
            self.canvas.clear_plan()
            return
        self.canvas.load(row["path"])
        self.draw_pins()

    def draw_pins(self):
        for it in list(self.canvas.scene().items()):
            if isinstance(it, PinItem):
                self.canvas.scene().removeItem(it)
        pid = self.plan_id()
        if not pid or not self.canvas.item:
            return
        pm = self.canvas.item.pixmap()
        W, H = pm.width(), pm.height()
        r = max(14, int(max(W, H) * 0.015))
        order = {p: i + 1 for i, p in enumerate(self._ids)}
        for pin in plans.pins(self.ctx.lib, pid):
            it = PinItem(self.canvas, "photo", pin["photo_id"], str(order.get(pin["photo_id"], "?")), "#1976d2", r)
            it.setPos(pin["x"] * W, pin["y"] * H)
            it.setToolTip(self.db.photo(pin["photo_id"])["filename"])
            self.canvas.scene().addItem(it)
        for rs in self.db.q("SELECT * FROM reserves WHERE plan_id=? AND x IS NOT NULL", (pid,)):
            col = "#2e7d32" if rs["status"] == "levée" else "#d32f2f"
            it = PinItem(self.canvas, "reserve", rs["id"], f"R{rs['num']}", col, r)
            it.setPos(rs["x"] * W, rs["y"] * H)
            it.setToolTip(rs["title"])
            self.canvas.scene().addItem(it)

    # --- interactions ---------------------------------------------------------------
    def drop_photos(self, ids, rel):
        pid = self.plan_id()
        if not pid:
            return
        for k, ph in enumerate(ids):
            plans.set_pin(self.ctx.lib, pid, ph, min(1, rel[0] + 0.015 * k), rel[1])
        self.draw_pins()
        self.changed.emit()

    def pin_moved(self, pin, rel):
        if pin.kind == "photo":
            plans.set_pin(self.ctx.lib, self.plan_id(), pin.ident, *rel)
        else:
            self.db.x("UPDATE reserves SET x=?, y=? WHERE id=?", (rel[0], rel[1], pin.ident))

    def pin_activated(self, pin):
        if pin.kind == "photo":
            self.open_photo.emit(pin.ident, self._ids)

    def pin_menu(self, pin, pos):
        m = QMenu(self)
        if pin.kind == "photo":
            m.addAction("Ouvrir la photo", lambda: self.open_photo.emit(pin.ident, self._ids))
            m.addAction("Retirer du plan", lambda: (plans.remove_pin(self.ctx.lib, self.plan_id(), pin.ident),
                                                    self.draw_pins()))
        else:
            m.addAction("Retirer la réserve du plan", lambda: (
                self.db.x("UPDATE reserves SET plan_id=NULL, x=NULL, y=NULL WHERE id=?", (pin.ident,)),
                self.draw_pins(), self.changed.emit()))
        m.exec(pos)

    def place_mode(self):
        sel = [it.data(Qt.UserRole) for it in self.photos.selectedItems()]
        if not sel or not self.plan_id():
            QMessageBox.information(self, "Plan", "Sélectionnez des photos dans la liste de gauche, puis cliquez "
                                                  "sur le plan à l'endroit voulu.")
            return
        self.canvas.viewport().setCursor(Qt.CrossCursor)
        self.canvas.place_callback = lambda x, y: self.drop_photos(sel, (x, y))

    def place_reserve(self, rid: int, on_done=None):
        if not self.plan_id():
            QMessageBox.information(self, "Plan", "Importez d'abord un plan pour ce chantier.")
            return False
        self.canvas.viewport().setCursor(Qt.CrossCursor)

        def cb(x, y):
            self.db.x("UPDATE reserves SET plan_id=?, x=?, y=? WHERE id=?", (self.plan_id(), x, y, rid))
            self.draw_pins()
            self.changed.emit()
            if on_done:
                on_done()
        self.canvas.place_callback = cb
        return True

    # --- gestion des plans -------------------------------------------------------------
    def import_plan(self):
        if not self.cid:
            return
        f, _ = QFileDialog.getOpenFileName(self, "Plan du chantier", str(Path.home()),
                                           "Plans (*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp)")
        if not f:
            return
        page = 0
        if f.lower().endswith(".pdf"):
            try:
                n = plans.pdf_page_count(f)
            except Exception as e:
                QMessageBox.warning(self, "Plan", f"PDF illisible : {e}\n(module pypdfium2 requis)")
                return
            if n > 1:
                page, ok = QInputDialog.getInt(self, "Page", f"Ce PDF a {n} pages. Laquelle importer ?", 1, 1, n)
                if not ok:
                    return
                page -= 1
        name, ok = QInputDialog.getText(self, "Nom du plan", "Nom :", text=Path(f).stem)
        if not ok:
            return
        try:
            pid = plans.import_plan(self.ctx.lib, self.cid, f, name.strip() or Path(f).stem, page)
        except Exception as e:
            QMessageBox.warning(self, "Plan", f"Import impossible : {e}")
            return
        self.set_chantier(self.cid)
        self.combo.setCurrentIndex(self.combo.findData(pid))
        self.changed.emit()

    def rename(self):
        pid = self.plan_id()
        if pid:
            name, ok = QInputDialog.getText(self, "Renommer", "Nom :", text=self.combo.currentText())
            if ok and name.strip():
                self.db.x("UPDATE plans SET name=? WHERE id=?", (name.strip(), pid))
                self.set_chantier(self.cid)

    def delete(self):
        pid = self.plan_id()
        if pid and QMessageBox.question(self, "Supprimer", "Supprimer ce plan et ses épingles ?") == QMessageBox.Yes:
            plans.delete_plan(self.ctx.lib, pid)
            self.set_chantier(self.cid)
            self.changed.emit()

    def export(self):
        pid = self.plan_id()
        if not pid:
            return
        dest, _ = QFileDialog.getSaveFileName(self, "Exporter le plan", str(Path.home() / f"{self.combo.currentText()}.png"),
                                              "PNG (*.png);;JPEG (*.jpg)")
        if dest:
            order = {p: i + 1 for i, p in enumerate(self._ids)}
            plans.render_with_pins(self.ctx.lib, pid, order).save(dest)

    def fit(self):
        if self.canvas.item:
            self.canvas.fitInView(self.canvas.item, Qt.KeepAspectRatio)
