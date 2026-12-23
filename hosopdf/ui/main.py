"""Cửa sổ chính: menu, trang chủ, chuyển màn."""
import os
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QFont, QKeySequence
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QFrame, QGridLayout, QLabel, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from .. import APP, VERSION
from ..core import common, journal
from . import theme
from .widgets import CFG, SERVICE, Form, Model, Table, ask, button, info, open_path, row, spin, warn


def _pages():
    from . import pages_batch as b, pages_pdf as p
    return {'edit': p.EditPage, 'blank1': p.BlankPage, 'blank2': lambda: b.BlankBatch('split'), 'clean': lambda: b.BlankBatch('remove'),
            'struct': lambda: p.DocPage('struct'), 'rule': lambda: p.DocPage('rule'), 'auto': lambda: p.DocPage('auto'), 'layer': b.LayerPage,
            'count': b.CountPage, 'move': b.ListPage, 'tree': b.TreePage, 'rename': b.RenamePage}


MENU = [('edit', 'Xử lý PDF cơ bản'), ('blank1', 'Tách theo trang trắng'), ('blank2', 'Tách trang trắng hàng loạt'), ('clean', 'Xoá trang trắng hàng loạt'),
        ('struct', 'Tách theo cấu trúc văn bản'), ('rule', 'Tách theo vùng và ký tự'), ('auto', 'OCR tách và đặt tên'), ('layer', 'Tạo PDF 2 lớp'),
        ('count', 'Đếm trang PDF'), ('move', 'Di chuyển / copy theo danh sách'), ('tree', 'Phân cấp thư mục'), ('rename', 'Đổi tên hàng loạt')]


class Home(QWidget):
    def __init__(self, go):
        super().__init__()
        self.setStyleSheet('Home{background:white}')
        self.setAttribute(Qt.WA_StyledBackground)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        head = QFrame()
        head.setObjectName('head')
        head.setFixedHeight(76)
        t = QLabel('Công cụ hồ sơ PDF')
        t.setStyleSheet('font-size:20px;font-weight:bold')
        ic = QLabel()
        ic.setPixmap(theme.app_icon().pixmap(44, 44))
        head.setLayout(row(ic, t, None, margins=(32, 0, 32, 0)))
        v.addWidget(head)
        g = QGridLayout()
        g.setContentsMargins(32, 24, 32, 24)
        g.setSpacing(14)
        self.tiles = {}
        for i, (k, name) in enumerate(MENU):
            b = QPushButton('  ' + name)
            b.setIcon(theme.icon(k))
            b.setIconSize(QSize(28, 28))
            b.setMinimumHeight(60)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet('QPushButton{background:white;border:1px solid #c9cdd3;border-radius:6px;text-align:left;padding:0 14px;font-size:14px;min-height:58px}'
                            'QPushButton:hover,QPushButton:focus{background:#f7faff;border-color:#2563eb}')
            b.clicked.connect(lambda _=0, k=k: go(k))
            g.addWidget(b, i // 4, i % 4)
            self.tiles[k] = b
        for c in range(4):
            g.setColumnStretch(c, 1)
        v.addLayout(g)
        v.addStretch(1)


class UndoDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Nhật ký và hoàn tác')
        self.resize(720, 420)
        self.m = Model([('time', 'Thời gian', 150), ('tool', 'Chức năng', 0), ('n', 'Số file', 70), ('tt', 'Tình trạng', 210)])
        self.t = Table(self.m)
        self.b = button('Hoàn tác', self.undo, main=True)
        v = QVBoxLayout(self)
        v.addWidget(self.t, 1)
        v.addLayout(row(None, button('Đóng', self.reject), self.b))
        self.load()

    def load(self):
        self.m.set([{**x, 'tt': f'Đã hoàn tác {x["undone"]}' if x['undone'] else f'Dừng giữa chừng ({x["open"]} file dở)' if x['open'] else 'Đã xong'} for x in journal.listing()])

    def undo(self):
        k = self.t.currentIndex().row()
        if k < 0 or self.m.rows[k]['undone']:
            return warn(self, 'Hãy chọn một lần chạy chưa hoàn tác.')
        if ask(self, f'Hoàn tác {self.m.rows[k]["n"]} file?'):
            from .pages_batch import show_undo
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                r = journal.undo(self.m.rows[k]['path'])
            finally:
                QApplication.restoreOverrideCursor()
            show_undo(self, r)
            self.load()


HELP = [('Xử lý PDF cơ bản', 'Thêm file, chọn trang, kéo thả để đổi thứ tự, rồi Lưu. Ctrl hoặc Shift để chọn nhiều trang.'),
        ('Trang trắng', 'Bấm vào trang để đổi giữa tách và giữ. Bản hàng loạt luôn ghi ra thư mục đích.'),
        ('Tách văn bản bằng OCR', 'Phân tích, xem các dòng màu cam, bấm khe giữa hai trang để tách hoặc nối, rồi Tách. Tên file sửa trực tiếp trong bảng.'),
        ('Số hiệu còn nghi ngờ', 'Không được đưa vào tên file. Kiểm tra rồi gõ tên trong bảng. Có thể đổi trong Cấu hình.'),
        ('PDF 2 lớp', 'Chạy lại với cùng thư mục đích sẽ làm tiếp các file còn thiếu.'),
        ('Di chuyển, phân cấp, đổi tên', 'Bấm Xem trước, kiểm tra bảng, rồi mới chạy. Hoàn tác ở nút trên màn hình hoặc trong menu Tệp.'),
        ('Thêm mô hình OCR', 'Chép file .traineddata vào thư mục dữ liệu › tessdata.')]


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP)
        self.setWindowIcon(theme.app_icon())
        self.resize(*CFG.get('size', [1240, 780]))
        self.setMinimumSize(980, 620)
        self.pages, self.make = {}, _pages()
        self.stack = QStackedWidget()
        self.home = Home(self.go)
        self.stack.addWidget(self.home)
        foot = QFrame()
        foot.setObjectName('bar')
        self.b_home = QPushButton('Trang chủ')
        self.b_home.setIcon(theme.icon('home', 16))
        self.b_home.clicked.connect(lambda: self.go(None))
        self.where = QLabel('')
        foot.setLayout(row(self.b_home, self.where, None, f'Phiên bản: {VERSION}', margins=(8, 4, 12, 4)))
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.stack, 1)
        v.addWidget(foot)
        self.setCentralWidget(w)
        mb = self.menuBar()
        m = mb.addMenu('Tệp')
        m.addAction('Nhật ký và hoàn tác…', lambda: UndoDialog(self).exec())
        m.addAction('Mở thư mục dữ liệu', lambda: open_path(common.app_dir()))
        m.addSeparator()
        m.addAction('Thoát', self.close)
        m = mb.addMenu('Chức năng')
        for i, (k, t) in enumerate(MENU):
            if i in (1, 4, 7, 8):
                m.addSeparator()
            m.addAction(t, lambda k=k: self.go(k))
        mb.addAction('Cấu hình', self.config)
        m = mb.addMenu('Trợ giúp')
        a = QAction('Hướng dẫn sử dụng', self, shortcut=QKeySequence('F1'))
        a.triggered.connect(self.help)
        m.addAction(a)
        m.addAction('Giới thiệu', self.about)
        self.go(None)

    def go(self, key):
        if key and key not in self.pages:
            self.pages[key] = self.make[key]()
            self.stack.addWidget(self.pages[key])
        w = self.pages[key] if key else self.home
        self.stack.setCurrentWidget(w)
        name = dict(MENU).get(key, '')
        self.where.setText(f'<b>{name}</b>')
        self.b_home.setVisible(bool(key))
        self.setWindowTitle(f'{name} - {APP}' if key else APP)

    def config(self):
        from .widgets import check, workers
        size = sum(e.stat().st_size for e in os.scandir(common.app_dir('ocr_cache'))) / 2**20

        def clear():
            for e in os.scandir(common.app_dir('ocr_cache')):
                os.remove(e.path)
            info(self, 'Đã xoá.')
        n = spin('workers', 1, 32, workers())
        Form(self, 'Cấu hình', [('Số việc chạy cùng lúc', n), ('', check('low', 'OCR hàng loạt chạy ưu tiên thấp', True)), ('', check('hold_so', 'Không đưa số hiệu nghi ngờ vào tên file', True)),
                                ('Trang trắng: bỏ lề', spin('bl_margin', 0, 30, 8, ' %')), ('Trang trắng: đậm hơn nền', spin('bl_delta', 10, 150, 60, ' mức')),
                                (f'Kết quả OCR đã lưu ({size:.0f} MB)', button('Xoá', clear))]).exec()

    def help(self):
        d = QDialog(self)
        d.setWindowTitle('Hướng dẫn sử dụng')
        d.resize(640, 420)
        t = QLabel('<br><br>'.join(f'<b>{a}</b><br>{b}' for a, b in HELP))
        t.setWordWrap(True)
        t.setAlignment(Qt.AlignTop)
        v = QVBoxLayout(d)
        v.addWidget(t, 1)
        v.addLayout(row(None, button('Đóng', d.accept)))
        d.exec()

    def about(self):
        info(self, f'{APP} {VERSION}\nChạy hoàn toàn trên máy, không kết nối mạng.\n\nThành phần: PyMuPDF (AGPL), Tesseract (Apache 2.0), Qt / PySide6 (LGPL), OpenCV (Apache 2.0), openpyxl (MIT), Noto Serif (OFL).')

    def closeEvent(self, e):
        run = [p for p in self.pages.values() if p.busy()]
        if run and not ask(self, 'Đang có việc chạy dở. Dừng và thoát?'):
            return e.ignore()
        ed = self.pages.get('edit')
        if ed and not ed.saved and ed.pages and not ask(self, 'Các trang trong "Xử lý PDF cơ bản" chưa lưu. Vẫn thoát?'):
            return e.ignore()
        for p in run:
            p.stop()
            t = p.task
            if t:
                t.ok.disconnect()
                t.err.disconnect()
                t.wait(8000)
        CFG.put(size=[self.width(), self.height()])
        SERVICE.close()
        e.accept()


def main():
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP)
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setFont(QFont('Segoe UI' if sys.platform == 'win32' else 'Noto Sans', 9))
    app.setStyleSheet(theme.QSS)
    w = Main()
    w.show()
    return app.exec()
