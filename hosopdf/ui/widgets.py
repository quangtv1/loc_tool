"""Các khối dùng chung: thanh chọn thư mục, bảng, việc nền, lưới trang."""
import os

from PySide6.QtCore import QAbstractTableModel, QItemSelectionModel, QModelIndex, QObject, QPoint, QRect, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QSpinBox, QTableView, QVBoxLayout, QWidget)

from ..core import common, jobs
from ..core.pdf import err_text, render
from . import theme

SERVICE = jobs.Service(2)


# ---------------------------------------------------------------- cài đặt
class Settings(dict):
    def __init__(self):
        self.path = os.path.join(common.app_dir(), 'cai_dat.json')
        super().__init__(common.read_json(self.path, {}) or {})

    def put(self, **kw):
        if any(self.get(k) != v for k, v in kw.items()):
            self.update(kw)
            common.write_json(self.path, self)


CFG = Settings()


def workers():
    return CFG.get('workers') or max(1, min(6, jobs.cpu() - 1))


# ---------------------------------------------------------------- việc nền
class Task(QThread):
    """fn(ctx) chạy ở luồng riêng; ctx.progress(xong, tổng, chữ), ctx.stop() để biết người dùng bấm Dừng."""
    tick = Signal(int, int, str)
    item = Signal(object)
    ok = Signal(object)
    err = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn, self.cancel = fn, False

    def stop(self):
        return self.cancel

    def progress(self, a, b, t=''):
        self.tick.emit(a, b, t)

    def run(self):
        try:
            r = self.fn(self)
        except Exception as e:
            self.err.emit(err_text(e))
        else:
            self.ok.emit(r)


class Later(QObject):
    """Đưa kết quả từ tiến trình con về luồng giao diện."""
    done = Signal(object, object)


# ---------------------------------------------------------------- nhỏ
def button(text, fn, main=False, tip=''):
    b = QPushButton(text)
    if main:
        b.setObjectName('main')
    b.clicked.connect(lambda: fn())
    b.setToolTip(tip)
    return b


def row(*items, stretch=None, margins=(0, 0, 0, 0)):
    h = QHBoxLayout()
    h.setContentsMargins(*margins)
    h.setSpacing(8)
    for w in items:
        if w is None:
            h.addStretch(1)
        elif isinstance(w, str):
            h.addWidget(QLabel(w))
        elif isinstance(w, QWidget):
            h.addWidget(w, 1 if w is stretch else 0)
        else:
            h.addLayout(w)
    return h


def info(parent, text, title=None):
    QMessageBox.information(parent, title or common.APP, text)


def warn(parent, text):
    QMessageBox.warning(parent, common.APP, text)


def ask(parent, text):
    return QMessageBox.question(parent, common.APP, text) == QMessageBox.Yes


def open_path(p):
    if p and os.path.exists(p):
        QDesktopServices.openUrl(QUrl.fromLocalFile(p))


class Note(QLabel):
    """Chữ tóm tắt; giữ khoảng cách giữa các mục (chữ có định dạng tự gộp dấu cách)."""

    def setText(self, t):
        super().setText(t.replace('   ', '&nbsp;' * 5))


class PathBar(QWidget):
    """Nhãn + ô đường dẫn + nút Chọn. Kéo thả được."""
    changed = Signal(str)

    def __init__(self, label, key, kind='dir', flt='PDF (*.pdf)', width=0):
        super().__init__()
        self.key, self.kind, self.flt = key, kind, flt
        self.edit = QLineEdit()
        self.edit.setClearButtonEnabled(True)
        self.edit.setText(CFG.get(key, '') if kind == 'dir' else '')
        lb = QLabel(label)
        if width:
            lb.setMinimumWidth(width)
        self.setLayout(row(lb, self.edit, button('Chọn', self.pick), stretch=self.edit))
        self.edit.editingFinished.connect(lambda: self.set(self.edit.text()))
        self._last = self.edit.text()
        self.setAcceptDrops(True)
        self.edit.setAcceptDrops(False)

    def pick(self):
        start = self.path() or CFG.get(self.key, '')
        p = QFileDialog.getExistingDirectory(self, 'Chọn thư mục', start) if self.kind == 'dir' else \
            QFileDialog.getOpenFileName(self, 'Chọn file', start, self.flt)[0]
        if p:
            self.set(p)

    def set(self, p):
        p = os.path.normpath(p.strip().strip('"')) if p.strip() else ''
        self.edit.setText(p)
        if p != self._last:
            self._last = p
            if p:
                CFG.put(**{self.key: p})
            self.changed.emit(p)

    def path(self):
        return self.edit.text().strip().strip('"')

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.set(e.mimeData().urls()[0].toLocalFile())


def combo(key, items, default=None, on=None):
    """items: [(giá trị, chữ)]; nhớ lựa chọn trong cài đặt."""
    c = QComboBox()
    for v, t in items:
        c.addItem(t, v)
    i = c.findData(CFG.get(key, default))
    c.setCurrentIndex(max(0, i))
    c.currentIndexChanged.connect(lambda _: (CFG.put(**{key: c.currentData()}), on and on()))
    return c


def check(key, text, default=False, on=None):
    c = QCheckBox(text)
    c.setChecked(CFG.get(key, default))
    c.toggled.connect(lambda v: (CFG.put(**{key: v}), on and on()))
    return c


def spin(key, lo, hi, default, suffix='', step=1, on=None):
    c = QDoubleSpinBox() if isinstance(step, float) else QSpinBox()
    if isinstance(step, float):
        c.setDecimals(2)
    c.setRange(lo, hi)
    c.setSingleStep(step)
    c.setSuffix(suffix)
    c.setValue(CFG.get(key, default))
    c.setKeyboardTracking(False)
    c.valueChanged.connect(lambda v: (CFG.put(**{key: v}), on and on()))
    return c


# ---------------------------------------------------------------- bảng
class Model(QAbstractTableModel):
    """rows: danh sách dict; cols: [(khoá, tiêu đề, rộng)]. checkable: có ô tick (khoá '_on')."""
    checked = Signal()

    def __init__(self, cols, checkable=False, editable=(), color=None):
        super().__init__()
        self.cols, self.checkable, self.editable, self.color, self.rows = cols, checkable, set(editable), color, []

    def set(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def refresh(self):
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(self.cols) - 1))

    def touch(self, i):
        self.dataChanged.emit(self.index(i, 0), self.index(i, len(self.cols) - 1))

    def rowCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(self.rows)

    def columnCount(self, p=QModelIndex()):
        return len(self.cols)

    def headerData(self, s, o, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            return self.cols[s][1] if o == Qt.Horizontal else s + 1

    def data(self, ix, role=Qt.DisplayRole):
        r, k = self.rows[ix.row()], self.cols[ix.column()][0]
        v = r.get(k, '')
        if role in (Qt.DisplayRole, Qt.EditRole):
            return v if v is not None else ''
        if role == Qt.ToolTipRole:
            return str(v) if isinstance(v, str) and len(v) > 25 else None
        if role == Qt.TextAlignmentRole and isinstance(v, (int, float)):
            return int(Qt.AlignCenter)
        if role == Qt.ForegroundRole and self.color:
            c = self.color(r, k)
            return QColor(c) if c else None
        if role == Qt.CheckStateRole and self.checkable and ix.column() == 0:
            return Qt.Checked if r.get('_on') else Qt.Unchecked

    def flags(self, ix):
        f = super().flags(ix)
        if self.checkable and ix.column() == 0:
            f |= Qt.ItemIsUserCheckable
        if self.cols[ix.column()][0] in self.editable:
            f |= Qt.ItemIsEditable
        return f

    def setData(self, ix, v, role=Qt.EditRole):
        r = self.rows[ix.row()]
        if role == Qt.CheckStateRole:
            r['_on'] = Qt.CheckState(v) == Qt.Checked
        elif role == Qt.EditRole:
            r[self.cols[ix.column()][0]] = v
        else:
            return False
        self.touch(ix.row())
        self.checked.emit()
        return True

    def sort(self, c, order=Qt.AscendingOrder):
        if not 0 <= c < len(self.cols):
            return
        k = self.cols[c][0]
        self.layoutAboutToBeChanged.emit()
        self.rows.sort(key=lambda r: (isinstance(r.get(k, ''), str), common.natural_key(r[k]) if isinstance(r.get(k), str) else r.get(k) or 0),
                       reverse=order == Qt.DescendingOrder)
        self.layoutChanged.emit()


class Table(QTableView):
    def __init__(self, model, sortable=False):
        super().__init__()
        self.setModel(model)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.verticalHeader().setDefaultSectionSize(26)
        self.verticalHeader().hide()
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setWordWrap(False)
        h = self.horizontalHeader()
        h.setHighlightSections(False)
        h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i, c in enumerate(model.cols):
            if c[2]:
                self.setColumnWidth(i, c[2])
            else:
                h.setSectionResizeMode(i, QHeaderView.Stretch)
        if sortable:
            h.setSortIndicator(-1, Qt.AscendingOrder)
            self.setSortingEnabled(True)

    def keyPressEvent(self, e):
        m = self.model()
        if e.key() == Qt.Key_Space and m.checkable:
            ix = self.selectionModel().selectedRows()
            on = not all(m.rows[i.row()].get('_on') for i in ix)
            for i in ix:
                m.rows[i.row()]['_on'] = on
            m.refresh()
            m.checked.emit()
        else:
            super().keyPressEvent(e)


# ---------------------------------------------------------------- khung màn
class Page(QWidget):
    """Khung một chức năng: phần trên tự đặt, thanh đáy có chữ tóm tắt, tiến độ và các nút."""

    def __init__(self):
        super().__init__()
        self.setObjectName('page')
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(12, 10, 12, 10)
        self.v.setSpacing(8)
        self.task = None
        self.note = Note('')
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.bar = QProgressBar()
        self.bar.hide()
        self.b_stop = button('Dừng', self.stop)
        self.b_stop.hide()
        self.locks = []

    def footer(self, *buttons):
        self.v.addWidget(self.bar)
        self.v.addLayout(row(self.note, None, self.b_stop, *buttons))
        self.locks += buttons

    def busy(self):
        return self.task is not None

    def start(self, fn, done, item=None, text='Đang xử lý'):
        if self.busy():
            return
        self.task = t = Task(fn, self)
        t.tick.connect(self._tick)
        if item:
            t.item.connect(item)
        t.ok.connect(lambda r: self._end(lambda: done(r)))
        t.err.connect(lambda e: self._end(lambda: warn(self, e)))
        self._was = [(b, b.isEnabled()) for b in self.locks]
        for b in self.locks:
            b.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.setFormat(text)
        self.bar.show()
        self.b_stop.setEnabled(True)
        self.b_stop.show()
        t.start()

    def _tick(self, a, b, t):
        self.bar.setRange(0, max(b, 1))
        self.bar.setValue(a)
        self.bar.setFormat(f'{t}  {a}/{b}  (%p%)' if t else f'{a}/{b}  (%p%)')

    def _end(self, then):
        t, self.task = self.task, None
        if t:
            t.wait()
            t.deleteLater()
        self.bar.hide()
        self.b_stop.hide()
        for b, on in self._was:
            b.setEnabled(on)
        then()

    def stop(self):
        if self.task:
            self.task.cancel = True
            self.b_stop.setEnabled(False)

    def need_dirs(self, src, dst=None):
        """Kiểm tra thư mục nguồn / đích trước khi chạy."""
        if not os.path.isdir(src.path()):
            warn(self, 'Chưa chọn thư mục nguồn, hoặc thư mục không còn.')
            return False
        if dst is not None:
            if not dst.path():
                warn(self, 'Chưa chọn thư mục đích.')
                return False
            if common.same_path(src.path(), dst.path()):
                warn(self, 'Thư mục đích phải khác thư mục nguồn.')
                return False
        return True

    def export(self, name, sheets):
        p, _ = QFileDialog.getSaveFileName(self, 'Xuất Excel', os.path.join(CFG.get('xlsx_dir', ''), name), 'Excel (*.xlsx)')
        if not p:
            return
        try:
            common.write_xlsx(p, sheets)
        except OSError as e:
            return warn(self, err_text(e))
        CFG.put(xlsx_dir=os.path.dirname(p))
        open_path(p)


class Form(QDialog):
    """Hộp thoại đơn giản: các dòng nhãn + ô nhập."""

    def __init__(self, parent, title, rows, width=420):
        super().__init__(parent)
        from PySide6.QtWidgets import QFormLayout
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        f = QFormLayout()
        f.setSpacing(10)
        for a, w in rows:
            f.addRow(a, w) if a else f.addRow(w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText('Đồng ý')
        bb.button(QDialogButtonBox.Cancel).setText('Đóng')
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v = QVBoxLayout(self)
        v.addLayout(f)
        v.addWidget(bb)


# ---------------------------------------------------------------- lưới trang
PAL = ['#2f7bd9', '#c0504d', '#5a9a3c', '#8064a2', '#d07a1c', '#1f9aa8', '#9a6b3f', '#c2458f']


class Grid(QAbstractScrollArea):
    """Lưới ảnh trang. Mỗi ô: {'f': đường dẫn, 'p': trang, 'r': góc xoay, 'band': số đoạn | None, 'cut': bool,
    'tag': chữ góc trái, 'tag2': chữ góc phải, 'off': mờ, 'warn': bool, 'cap': chữ dưới, 'hl': khung tô sáng}"""
    sel_changed = Signal()
    clicked = Signal(int)
    gap = Signal(int)
    opened = Signal(int)
    moved = Signal(int)
    menu = Signal(int, QPoint)

    def __init__(self, drag=False):
        super().__init__()
        self.items, self.sel, self.cur, self.drag = [], set(), -1, drag
        self.tw, self.pix, self.wait = CFG.get('thumb', 150), {}, set()
        self.setFocusPolicy(Qt.StrongFocus)
        self.viewport().setMouseTracking(True)
        self.setStyleSheet('Grid{background:white;border:1px solid #d4d4d4}')
        self.setFrameShape(QFrame.NoFrame)
        self.later = Later()
        self.later.done.connect(self._got)
        self.gen, self.press, self.dropat, self.hot = 0, None, -1, -1
        self.verticalScrollBar().valueChanged.connect(lambda _: self.viewport().update())

    # bố cục
    def cell(self):
        return QSize(self.tw + 26, int(self.tw * 1.42) + 34)

    def ncol(self):
        return max(1, (self.viewport().width() - 10) // self.cell().width())

    def rect_of(self, i):
        c, n = self.cell(), self.ncol()
        return QRect(10 + (i % n) * c.width(), 10 + (i // n) * c.height() - self.verticalScrollBar().value(), c.width(), c.height())

    def _bars(self):
        n = (len(self.items) + self.ncol() - 1) // self.ncol()
        h = n * self.cell().height() + 20
        self.verticalScrollBar().setRange(0, max(0, h - self.viewport().height()))
        self.verticalScrollBar().setPageStep(self.viewport().height())
        self.verticalScrollBar().setSingleStep(40)

    def resizeEvent(self, e):
        self._bars()

    def set_items(self, items, keep=False):
        self.items = items
        if not keep:
            self.sel, self.cur = set(), -1
            self.verticalScrollBar().setValue(0)
        self.sel = {i for i in self.sel if i < len(items)}
        self._bars()
        self.viewport().update()

    def zoom(self, d):
        self.tw = max(90, min(420, self.tw + d))
        CFG.put(thumb=self.tw)
        self.pix.clear()
        self.wait.clear()
        self.gen += 1
        self._bars()
        self.viewport().update()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(20 if e.angleDelta().y() > 0 else -20)
        else:
            super().wheelEvent(e)

    def forget(self):
        self.pix.clear()
        self.wait.clear()
        self.gen += 1

    # ảnh
    def _ask(self, k):
        if k in self.pix or k in self.wait or len(self.wait) > 24:
            return
        self.wait.add(k)
        g = self.gen
        try:
            f = SERVICE.submit(render, k[0], k[1], int(self.tw * self.devicePixelRatioF()), k[2])
        except RuntimeError:
            return
        f.add_done_callback(lambda f: self.later.done.emit((g, k), None if f.cancelled() or f.exception() else f.result()))

    def _got(self, gk, data):
        g, k = gk
        if g != self.gen:
            return
        self.wait.discard(k)
        pm = QPixmap()
        if data:
            pm.loadFromData(data)
        if len(self.pix) > 1500:
            for x in list(self.pix)[:500]:
                del self.pix[x]
        self.pix[k] = pm
        self.viewport().update()

    # vẽ
    def paintEvent(self, e):
        p = QPainter(self.viewport())
        p.fillRect(e.rect(), QColor('white'))
        if not self.items:
            return
        fm, vis = QFontMetrics(self.font()), self.viewport().rect()
        n, ch = self.ncol(), self.cell().height()
        first = max(0, (self.verticalScrollBar().value() - 10) // ch * n)
        for i in range(first, len(self.items)):
            r = self.rect_of(i)
            if r.top() > vis.bottom():
                break
            it = self.items[i]
            k = (it['f'], it['p'], it.get('r', 0) % 360)
            box = QRect(r.x() + 12, r.y() + 4, self.tw, int(self.tw * 1.42))
            if i in self.sel:
                p.fillRect(box.adjusted(-5, -4, 5, 27), QColor(theme.SEL))
            pm = self.pix.get(k)
            if pm is None:
                self._ask(k)
            if pm is not None and not pm.isNull():
                s = pm.size().scaled(box.size(), Qt.KeepAspectRatio)
                t = QRect(box.x() + (box.width() - s.width()) // 2, box.y() + (box.height() - s.height()) // 2, s.width(), s.height())
                p.setOpacity(0.35 if it.get('off') else 1)
                p.drawPixmap(t, pm)
                p.setOpacity(1)
            else:
                t = box
                p.fillRect(t, QColor('#f4f4f4'))
                p.setPen(QColor(theme.SUB))
                p.drawText(t, Qt.AlignCenter, '…' if pm is None else 'Không đọc được')
            p.setPen(QPen(QColor(theme.ORANGE if it.get('warn') else theme.BLUE if i in self.sel else theme.LINE), 2 if it.get('warn') or i in self.sel else 1))
            p.drawRect(t)
            if it.get('hl'):
                x0, y0, x1, y1 = it['hl']
                p.fillRect(QRect(int(t.x() + x0 * t.width()), int(t.y() + y0 * t.height()) - 1, int((x1 - x0) * t.width()), int((y1 - y0) * t.height()) + 3), QColor(255, 214, 0, 110))
            if it.get('band') is not None:
                p.fillRect(box.x(), box.bottom() + 5, box.width(), 4, QColor(PAL[it['band'] % len(PAL)]))
            for key, right in (('tag', False), ('tag2', True)):
                if it.get(key):
                    w = fm.horizontalAdvance(it[key]) + 10
                    q = QRect(t.right() - w + 1 if right else t.x(), t.y(), w, fm.height() + 2)
                    p.fillRect(q, QColor(it.get(key + '_c') or ('#555' if right else theme.BLUE)))
                    p.setPen(QColor('white'))
                    p.drawText(q, Qt.AlignCenter, it[key])
            p.setPen(QColor(theme.TEXT))
            cap = QRect(box.x(), box.bottom() + 10, box.width(), fm.height())
            p.drawText(cap, Qt.AlignCenter, fm.elidedText(it.get('cap') or str(i + 1), Qt.ElideRight, cap.width()))
            if it.get('cut') and i:
                p.fillRect(r.x(), box.y(), 4, box.height(), QColor(theme.RED))
            elif self.hot == i and i:
                p.fillRect(r.x(), box.y(), 4, box.height(), QColor('#d0d0d0'))
            if self.dropat == i or (self.dropat == len(self.items) and i == len(self.items) - 1):
                p.fillRect(r.x() if self.dropat == i else r.right() - 3, box.y(), 4, box.height(), QColor(theme.GREEN))

    # chuột, phím
    def at(self, pos):
        """(ô, đang ở khe trước ô?)"""
        c, n = self.cell(), self.ncol()
        x, y = pos.x() - 10, pos.y() - 10 + self.verticalScrollBar().value()
        if x < 0 or y < 0 or x // c.width() >= n:
            return -1, False
        i = (y // c.height()) * n + x // c.width()
        return (i, x % c.width() < 9) if i < len(self.items) else (-1, False)

    def select(self, s, cur=None):
        self.sel = set(s)
        if cur is not None:
            self.cur = cur
        self.viewport().update()
        self.sel_changed.emit()

    def mousePressEvent(self, e):
        i, gap = self.at(e.position().toPoint())
        if e.button() == Qt.RightButton:
            if i >= 0:
                if i not in self.sel:
                    self.select({i}, i)
                self.menu.emit(i, e.globalPosition().toPoint())
            return
        if i < 0:
            return self.select(())
        if gap and i and not self.drag:
            return self.gap.emit(i)
        m = e.modifiers()
        if m & Qt.ShiftModifier and self.cur >= 0:
            a, b = sorted((self.cur, i))
            self.select(self.sel | set(range(a, b + 1)) if m & Qt.ControlModifier else range(a, b + 1))
        elif m & Qt.ControlModifier:
            self.select(self.sel ^ {i}, i)
        elif i in self.sel and self.drag:
            self.press = (e.position().toPoint(), i)  # chờ xem có kéo không
        else:
            self.select({i}, i)
            self.press = (e.position().toPoint(), i)
            self.clicked.emit(i)

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        i, gap = self.at(pos)
        if self.drag and self.press and e.buttons() & Qt.LeftButton and (pos - self.press[0]).manhattanLength() > 8:
            i = i if i >= 0 else len(self.items)
            if i < len(self.items) and pos.x() > self.rect_of(i).center().x():
                i += 1
            self.dropat = i
            if pos.y() < 30 or pos.y() > self.viewport().height() - 30:
                b = self.verticalScrollBar()
                b.setValue(b.value() + (-30 if pos.y() < 30 else 30))
            self.viewport().update()
            return
        h = i if gap and not self.drag else -1
        if h != self.hot:
            self.hot = h
            self.viewport().setCursor(Qt.SplitHCursor if h > 0 else Qt.ArrowCursor)
            self.viewport().update()

    def mouseReleaseEvent(self, e):
        d, pr, self.dropat, self.press = self.dropat, self.press, -1, None
        if d >= 0:
            self.moved.emit(d)
        elif pr and self.drag and not e.modifiers() and len(self.sel) > 1:
            self.select({pr[1]}, pr[1])
        self.viewport().update()

    def mouseDoubleClickEvent(self, e):
        i, gap = self.at(e.position().toPoint())
        if i >= 0 and not gap:
            self.opened.emit(i)

    def show_item(self, i):
        r, b = self.rect_of(i), self.verticalScrollBar()
        if r.top() < 0:
            b.setValue(b.value() + r.top() - 6)
        elif r.bottom() > self.viewport().height():
            b.setValue(b.value() + r.bottom() - self.viewport().height() + 6)

    def keyPressEvent(self, e):
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -self.ncol(), Qt.Key_Down: self.ncol()}.get(e.key())
        if step and self.items:
            i = max(0, min(len(self.items) - 1, self.cur + step))
            self.select({i}, i)
            self.show_item(i)
            self.clicked.emit(i)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.cur >= 0:
            self.opened.emit(self.cur)
        elif e.key() == Qt.Key_A and e.modifiers() & Qt.ControlModifier:
            self.select(range(len(self.items)))
        else:
            super().keyPressEvent(e)


class Canvas(QWidget):
    """Một trang phóng to; có thể tô dòng chữ và kéo chuột khoanh vùng."""
    region = Signal(object)
    line = Signal(int)

    def __init__(self):
        super().__init__()
        self.pm, self.lines, self.box, self.a, self.pick, self.marks = QPixmap(), [], None, None, False, []
        self.setMinimumSize(300, 380)

    def target(self):
        s = self.pm.size().scaled(self.size(), Qt.KeepAspectRatio)
        return QRect((self.width() - s.width()) // 2, (self.height() - s.height()) // 2, s.width(), s.height())

    def _r(self, b):
        t = self.target()
        return QRect(int(t.x() + b[0] * t.width()), int(t.y() + b[1] * t.height()), int((b[2] - b[0]) * t.width()), int((b[3] - b[1]) * t.height()))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor('#e8e8e8'))
        if self.pm.isNull():
            return
        p.drawPixmap(self.target(), self.pm)
        for b in self.marks:
            p.fillRect(self._r(b).adjusted(-2, -1, 2, 1), QColor(255, 214, 0, 110))
        if self.box:
            p.setPen(QPen(QColor(theme.BLUE), 2, Qt.DashLine))
            p.drawRect(self._r(self.box))

    def _n(self, pos):
        t = self.target()
        return (max(0, min(1, (pos.x() - t.x()) / max(1, t.width()))), max(0, min(1, (pos.y() - t.y()) / max(1, t.height()))))

    def mousePressEvent(self, e):
        self.a = self._n(e.position())

    def mouseMoveEvent(self, e):
        if self.a and self.pick:
            b = self._n(e.position())
            self.box = [min(self.a[0], b[0]), min(self.a[1], b[1]), max(self.a[0], b[0]), max(self.a[1], b[1])]
            self.update()

    def mouseReleaseEvent(self, e):
        if self.a is None:
            return
        b, a, self.a = self._n(e.position()), self.a, None
        if self.pick and abs(a[0] - b[0]) > .02 and abs(a[1] - b[1]) > .01:
            self.region.emit([round(x, 4) for x in self.box])
            return
        for i, l in enumerate(self.lines):
            x0, y0, x1, y1 = l['b']
            if x0 <= b[0] <= x1 and y0 - .004 <= b[1] <= y1 + .004:
                self.line.emit(i)
                return


class Viewer(QDialog):
    """Xem lớn một trang, ← → chuyển trang."""

    def __init__(self, parent, items, i, extra=None, actions=()):
        super().__init__(parent)
        self.items, self.extra = items, extra
        self.setWindowTitle('Xem trang')
        self.setWindowFlag(Qt.WindowMaximizeButtonHint)
        self.cv = Canvas()
        self.lb = QLabel()
        self.side = QLabel()
        self.side.setWordWrap(True)
        self.side.setAlignment(Qt.AlignTop)
        self.side.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.side.setFixedWidth(300)
        self.side.setVisible(bool(extra))
        acts = [button(t, lambda f=f: (f(self.i), self.go(self.i))) for t, f in actions]
        v = QVBoxLayout(self)
        v.addLayout(row(button('‹', lambda: self.go(self.i - 1)), button('›', lambda: self.go(self.i + 1)), self.lb, None, *acts, button('Đóng', self.accept)))
        v.addLayout(row(self.cv, self.side, stretch=self.cv), 1)
        for b in self.findChildren(QPushButton):
            b.setFocusPolicy(Qt.NoFocus)
            b.setAutoDefault(False)
        self.later = Later()
        self.later.done.connect(self._got)
        g = parent.window().size() if parent else QSize(1200, 800)
        self.resize(int(g.width() * .9), int(g.height() * .95))
        self.go(i)

    def go(self, i):
        self.i = i = max(0, min(len(self.items) - 1, i))
        it = self.items[i]
        self.lb.setText(f'<b>Trang {i + 1}</b> / {len(self.items)}')
        if self.extra:
            self.side.setText(self.extra(i))
        try:
            f = SERVICE.submit(render, it['f'], it['p'], 1400, it.get('r', 0) % 360)
        except RuntimeError:
            return
        f.add_done_callback(lambda f: self.later.done.emit(i, None if f.cancelled() or f.exception() else f.result()))

    def _got(self, i, data):
        if i == self.i and data:
            pm = QPixmap()
            pm.loadFromData(data)
            self.cv.pm = pm
            self.cv.update()

    def keyPressEvent(self, e):
        d = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_PageUp: -1, Qt.Key_PageDown: 1}.get(e.key())
        if d:
            self.go(self.i + d)
        else:
            super().keyPressEvent(e)


__all__ = [n for n in dir() if n[0] != '_']
