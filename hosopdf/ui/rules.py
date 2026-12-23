"""Hộp thoại quy tắc tách: bấm dòng chữ hoặc khoanh vùng trên trang mẫu."""
import os

from PySide6.QtCore import QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QLineEdit, QVBoxLayout, QWidget

from ..core import common, split
from ..core.pdf import render
from .widgets import CFG, SERVICE, Canvas, Later, Model, Table, button, row, warn


class RulesDialog(QDialog):
    def __init__(self, parent, path, pages, i=0):
        super().__init__(parent)
        self.setWindowTitle('Quy tắc tách')
        self.resize(1060, 680)
        self.path, self.pages, self.i = path, pages, i
        self.rules = [dict(r) for r in CFG['rules']]
        self.cv = Canvas()
        self.cv.pick = True
        self.cv.line.connect(self.take)
        self.cv.region.connect(self.region)
        self.later = Later()
        self.later.done.connect(self._got)
        self.model = Model([('t', 'Chữ tìm', 0), ('kind', 'Kiểu', 100), ('code', 'Mã', 60), ('vung', 'Vùng', 60), ('hit', 'Khớp', 60)])
        self.table = Table(self.model)
        self.table.selectionModel().currentRowChanged.connect(lambda a, _: self.show_rule(a.row()))
        self.text, self.code, self.kind, self.reg = QLineEdit(), QLineEdit(), QComboBox(), None
        self.code.setFixedWidth(80)
        for k, t in split.RULE_KIND.items():
            self.kind.addItem(t, k)
        L = QWidget()
        L.setFixedWidth(470)
        v = QVBoxLayout(L)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.table, 1)
        v.addLayout(row('Chữ tìm:', self.text, stretch=self.text))
        v.addLayout(row('Kiểu:', self.kind, 'Mã:', self.code, None, button('Bỏ vùng', lambda: self.region(None))))
        v.addLayout(row(button('Thêm', self.add), button('Cập nhật', self.update_rule), button('Xoá', self.remove), button('Lên', lambda: self.shift(-1)), button('Xuống', lambda: self.shift(1)), None))
        v.addLayout(row(button('Mở bộ mẫu…', self.load), button('Lưu bộ mẫu…', self.save), None))
        self.nav = row(button('‹', lambda: self.go(-1)), button('›', lambda: self.go(1)), 'Bấm dòng chữ để lấy, kéo chuột để khoanh vùng', None, button('Đóng', self.reject), button('Dùng', self.done_ok, main=True))
        main = QVBoxLayout(self)
        main.addLayout(row(L, self.cv, stretch=self.cv), 1)
        main.addLayout(self.nav)
        self.refresh()
        self.go(0)

    def go(self, d):
        if not self.path or not self.pages:
            return
        self.i = max(0, min(len(self.pages) - 1, self.i + d))
        self.cv.lines = self.pages[self.i]['lines'] if self.pages[self.i] else []
        i = self.i
        SERVICE.submit(render, self.path, i, 1100).add_done_callback(lambda f: self.later.done.emit(i, None if f.exception() else f.result()))
        self.mark()

    def _got(self, i, data):
        if data and i == self.i:
            p = QPixmap()
            p.loadFromData(data)
            self.cv.pm = p
            self.cv.update()

    def mark(self):
        m = [split.rule_match(r, self.cv.lines) for r in self.rules]
        self.cv.marks = [x[0]['b'] for x in m if x]
        self.cv.update()

    def refresh(self, cur=-1):
        self.model.set([{**r, 'kind': split.RULE_KIND[r['m']], 'vung': 'Có' if r.get('reg') else '',
                         'hit': sum(bool(p and split.rule_match(r, p['lines'])) for p in self.pages)} for r in self.rules])
        if cur >= 0:
            self.table.selectRow(cur)
        self.mark()

    def show_rule(self, k):
        if 0 <= k < len(self.rules):
            r = self.rules[k]
            self.text.setText(r['t'])
            self.code.setText(r['code'])
            self.kind.setCurrentIndex(self.kind.findData(r['m']))
            self.region(r.get('reg'))

    def take(self, i):
        t = self.cv.lines[i]['t'].strip()
        self.text.setText(t)
        self.code.setText(''.join(w[0] for w in split.norm(t).split()[:4]))

    def region(self, r):
        self.reg = self.cv.box = r
        self.cv.update()

    def current(self):
        t = self.text.text().strip()
        if not t or (self.kind.currentData() != 'pattern' and not split.norm(t)):
            return warn(self, 'Chưa nhập chữ cần tìm.')
        return {'t': t, 'code': common.clean_name(self.code.text(), ''), 'm': self.kind.currentData(), 'reg': self.reg}

    def add(self):
        r = self.current()
        if r:
            self.rules.append(r)
            self.refresh(len(self.rules) - 1)

    def update_rule(self):
        k, r = self.table.currentIndex().row(), self.current()
        if r and k >= 0:
            self.rules[k] = r
            self.refresh(k)

    def remove(self):
        k = self.table.currentIndex().row()
        if k >= 0:
            del self.rules[k]
            self.refresh(min(k, len(self.rules) - 1))

    def shift(self, d):
        k = self.table.currentIndex().row()
        if k >= 0 and 0 <= k + d < len(self.rules):
            self.rules[k], self.rules[k + d] = self.rules[k + d], self.rules[k]
            self.refresh(k + d)

    def load(self):
        p, _ = QFileDialog.getOpenFileName(self, 'Mở bộ mẫu', CFG.get('mau_dir', ''), 'Bộ mẫu (*.json)')
        r = common.read_json(p) if p else None
        if p and not (isinstance(r, list) and all(isinstance(x, dict) and {'t', 'code', 'm'} <= set(x) and x['m'] in split.RULE_KIND for x in r)):
            return warn(self, 'File này không phải bộ mẫu quy tắc tách.')
        if r:
            self.rules = r
            self.refresh(0)

    def save(self):
        p, _ = QFileDialog.getSaveFileName(self, 'Lưu bộ mẫu', os.path.join(CFG.get('mau_dir', ''), 'quy_tac_tach.json'), 'Bộ mẫu (*.json)')
        if p:
            CFG.put(mau_dir=os.path.dirname(p))
            common.write_json(p, self.rules)

    def done_ok(self):
        CFG.put(rules=self.rules)
        self.accept()
