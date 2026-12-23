"""Chạy từng màn từ đầu đến cuối, không hiện cửa sổ. Ảnh chụp ghi vào HOSOPDF_SHOTS nếu có."""
import os
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pymupdf
import pytest
from helpers import QH, make, texts
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from test_core import DOC1, put, tree

from hosopdf.ui import main as M, theme, widgets as W

SAID = []


@pytest.fixture(scope='session')
def win():
    a = QApplication.instance() or QApplication([])
    a.setStyle('Fusion')
    for f in ('segoeui.ttf', 'segoeuib.ttf'):
        if os.path.exists('C:/Windows/Fonts/' + f):
            QFontDatabase.addApplicationFont('C:/Windows/Fonts/' + f)
    a.setFont(QFont('Segoe UI', 9))
    a.setStyleSheet(theme.QSS)
    QMessageBox.information = lambda p, t, x: SAID.append(x)
    QMessageBox.warning = lambda p, t, x: SAID.append('! ' + x)
    QMessageBox.question = lambda p, t, x: SAID.append('? ' + x) or QMessageBox.Yes
    for m in ('ui.widgets', 'ui.pages_pdf', 'ui.pages_batch', 'ui.main'):
        setattr(__import__('hosopdf.' + m, fromlist=['x']), 'open_path', lambda p: None)
    w = M.Main()
    w.show()
    yield w
    w.close()


def spin(cond, t=90):
    end = time.time() + t
    while not cond():
        assert time.time() < end, 'quá lâu'
        QApplication.processEvents()
        time.sleep(.01)


def idle(p):
    spin(lambda: not p.busy())
    QApplication.processEvents()


def shot(win, name):
    d = os.environ.get('HOSOPDF_SHOTS')
    if d:
        t = time.time()
        g = getattr(win.stack.currentWidget(), 'grid', None)
        spin(lambda: not (g and g.wait) or time.time() - t > 5)
        win.grab().save(os.path.join(d, name + '.png'))


def go(win, k):
    win.go(k)
    SAID.clear()
    return win.pages[k]


def pickers(mp, save=None, folder=None, files=None):
    mp.setattr(QFileDialog, 'getSaveFileName', lambda *a, **k: (str(save), ''))
    mp.setattr(QFileDialog, 'getExistingDirectory', lambda *a, **k: str(folder))
    mp.setattr(QFileDialog, 'getOpenFileNames', lambda *a, **k: ([str(f) for f in files or ()], ''))
    mp.setattr(QFileDialog, 'getOpenFileName', lambda *a, **k: (str(files[0]) if files else '', ''))


def test_home(win):
    win.go(None)
    shot(win, 'home')
    assert len(win.home.tiles) == 12
    QTest.mouseClick(win.home.tiles['count'], Qt.LeftButton)
    assert win.stack.currentWidget().title == 'Đếm trang PDF'


def test_edit(win, tmp_path, monkeypatch):
    p = go(win, 'edit')
    a, b = make(tmp_path / 'a.pdf', [['A1'], ['A2'], ['A3']]), make(tmp_path / 'b.pdf', [['B1'], ['B2']])
    (tmp_path / 'x.pdf').write_text('hong')
    pickers(monkeypatch, tmp_path / 'o.pdf', files=[a, b, tmp_path / 'x.pdf'])
    p.add()
    idle(p)
    assert len(p.pages) == 5 and 'x.pdf' in SAID[0]
    p.grid.select({4})
    p.move_to(0)
    p.rotate(90)
    p.grid.select({1})
    p.delete()
    assert [(x['f'], x['p'], x['r']) for x in p.pages] == [(1, 1, 90), (0, 1, 0), (0, 2, 0), (1, 0, 0)]
    p.undo(); p.undo(); p.redo(); p.redo()
    r = p.grid.rect_of(3).center()  # kéo thả bằng chuột: trang 4 về trước trang 2
    v = p.grid.viewport()
    p.grid.select({3}, 3)
    QTest.mousePress(v, Qt.LeftButton, pos=r)
    t = p.grid.rect_of(1)
    ev = lambda pos: QTest.mouseMove(v, pos)
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    for pos in (r + QPoint(-20, 0), t.topLeft() + QPoint(15, 60)):
        QApplication.sendEvent(v, QMouseEvent(QEvent.MouseMove, QPointF(pos), QPointF(v.mapToGlobal(pos)), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(v, Qt.LeftButton, pos=t.topLeft() + QPoint(15, 60))
    assert [(x['f'], x['p']) for x in p.pages] == [(1, 1), (1, 0), (0, 1), (0, 2)]
    shot(win, 'edit')
    p.save(False)
    idle(p)
    assert texts(tmp_path / 'o.pdf') == ['B2', 'B1', 'A2', 'A3'] and p.saved


def test_blank_one(win, tmp_path, monkeypatch):
    p = go(win, 'blank1')
    src = make(tmp_path / 'hs.pdf', [['Trang một của hồ sơ'], [], ['Trang hai của hồ sơ'], ['Trang ba của hồ sơ'], []], scan=True)
    p.src.set(src)
    idle(p)
    assert p.segs == [[0], [2, 3]]
    p.cut(3)
    p.toggle(1)
    assert p.segs == [[0, 1, 2], [3]]
    p.model.setData(p.model.index(1, 1), 'Tên/riêng', Qt.EditRole)
    shot(win, 'blank1')
    pickers(monkeypatch, folder=tmp_path / 'o')
    p.run()
    idle(p)
    assert tree(tmp_path / 'o') == ['Tên_riêng.pdf', 'hs_001.pdf'] and len(texts(tmp_path / 'o/hs_001.pdf')) == 3


@pytest.mark.parametrize('key', ['blank2', 'clean'])
def test_blank_batch(win, tmp_path, monkeypatch, key):
    p = go(win, key)
    n = tmp_path / 'n'
    (n / 'P1').mkdir(parents=True)
    make(n / 'P1/a.pdf', [['Trang một của hồ sơ'], [], ['Trang hai của hồ sơ']], scan=True)
    make(n / 'b.pdf', [['Trang một của hồ sơ'], ['Trang hai của hồ sơ']], scan=True)
    make(n / 'trang.pdf', [[], []], scan=True)
    (n / 'hong.pdf').write_text('x')
    p.src.set(str(n))
    p.dst.set(str(tmp_path / 'o'))
    p.scan()
    idle(p)
    plan = {r['rel'].replace(os.sep, '/'): r['plan'] for r in p.model.rows}
    assert plan['P1/a.pdf'] == ('Tách thành 2 file' if key == 'blank2' else 'Xoá 1 trang') and plan['b.pdf'] == 'Chép nguyên'
    assert plan['hong.pdf'].startswith('Lỗi') and plan['trang.pdf'].startswith('Bỏ qua')
    p.table.selectRow([r['b'] for r in p.model.rows].index('2'))
    assert len(p.grid.items) == 1
    shot(win, key)
    p.run()
    idle(p)
    want = ['P1/a/a_001.pdf', 'P1/a/a_002.pdf', 'b/b_001.pdf'] if key == 'blank2' else ['P1/a.pdf', 'b.pdf']
    assert tree(tmp_path / 'o') == want
    pickers(monkeypatch, save=tmp_path / 'r.xlsx')
    p.excel()
    assert (tmp_path / 'r.xlsx').stat().st_size > 3000


HS = [DOC1[:-1], ['Trang tiếp theo của văn bản'] * 24 + ['Nơi nhận: như trên'], [*QH, '', 'Số: 9/TB-TGPL', '', 'THÔNG BÁO', 'Về lịch làm việc'] + ['Nội dung thông báo.'] * 20]


def test_doc_auto(win, tmp_path, monkeypatch):
    p = go(win, 'auto')
    src = make(tmp_path / 'hs.pdf', HS, scan=True)
    p.src.set(src)
    idle(p)
    assert [r['n'] for r in p.model.rows] == [2, 1], p.segs
    assert '9-TB-TGPL' in p.model.rows[1]['name'] and 'THONGBAO' in p.model.rows[1]['name']
    shot(win, 'auto')
    p.toggle(1)
    assert [r['n'] for r in p.model.rows] == [1, 1, 1]
    p.toggle(1)
    pickers(monkeypatch, folder=tmp_path / 'o', save=tmp_path / 'r.xlsx')
    p.excel()
    p.run()
    idle(p)
    assert len(tree(tmp_path / 'o')) == 2 and (tmp_path / 'r.xlsx').exists()
    v = W.Viewer(p, p.grid.items, 0)
    spin(lambda: not v.cv.pm.isNull(), 20)
    v.close()


def test_doc_rule(win, tmp_path, monkeypatch):
    from hosopdf.ui.rules import RulesDialog
    p = go(win, 'rule')
    p.src.set(make(tmp_path / 'hs2.pdf', HS, scan=True))
    idle(p)
    assert [r['n'] for r in p.model.rows] == [2, 1] and p.model.rows[1]['name'].endswith('_TB')
    d = RulesDialog(p, p.path, p.pages, 2)
    d.show()
    spin(lambda: not d.cv.pm.isNull(), 20)
    i = next(i for i, l in enumerate(d.cv.lines) if l['t'].startswith('Số'))
    d.take(i)
    d.region([0, 0, 1, .4])
    d.add()
    assert d.model.rows[-1]['hit'] == 1 and d.rules[-1]['reg'] == [0, 0, 1, .4]
    if os.environ.get('HOSOPDF_SHOTS'):
        d.grab().save(os.environ['HOSOPDF_SHOTS'] + '/rules.png')
    d.done_ok()
    p.replan()
    shot(win, 'rule')


def test_layer(win, tmp_path, monkeypatch):
    p = go(win, 'layer')
    n = tmp_path / 'n'
    n.mkdir()
    make(n / 's.pdf', [DOC1, DOC1], scan=True)
    make(n / 'chu.pdf', [DOC1])
    p.src.set(str(n))
    p.dst.set(str(tmp_path / 'o'))
    p.scan()
    idle(p)
    assert {r['rel']: r['plan'] for r in p.model.rows} == {'s.pdf': 'OCR 2 trang', 'chu.pdf': 'Chép nguyên'}
    p.run()
    idle(p)
    shot(win, 'layer')
    assert [r['kq'] for r in p.model.rows] == ['Xong', 'Xong'] and all('QUYẾT ĐỊNH' in t for t in texts(tmp_path / 'o/n/s.pdf'))
    p.scan()
    idle(p)
    p.run()
    idle(p)
    assert {r['kq'] for r in p.model.rows} == {'Bỏ qua, đích đã có'}


def test_count(win, tmp_path, monkeypatch):
    p = go(win, 'count')
    n = tmp_path / 'n'
    (n / 'P1/H1').mkdir(parents=True)
    make(n / 'P1/H1/a.pdf', [['x'], ['y']])
    make(n / 'b.pdf', [['x']])
    (n / 'hong.pdf').write_text('x')
    p.src.set(str(n))
    p.count()
    idle(p)
    assert len(p.m_dir.rows) == 2 and sum(r['qd'] for r in p.m_file.rows) == 3 and len(p.m_err.rows) == 1
    p.find.setText('p1')
    assert len(p.m_file.rows) == 1
    p.find.setText('')
    shot(win, 'count')
    pickers(monkeypatch, save=tmp_path / 'r.xlsx')
    p.excel()
    assert (tmp_path / 'r.xlsx').exists()


def test_move(win, tmp_path):
    p = go(win, 'move')
    put(tmp_path / 'n', 'P1/HS01.pdf', 'P1/HS02.pdf')
    before = tree(tmp_path / 'n')
    p.src.set(str(tmp_path / 'n'))
    p.dst.set(str(tmp_path / 'o'))
    p.names.setPlainText('HS01\nHS07')
    W.CFG.put(mv_op='move')
    p.scan()
    idle(p)
    p.run()
    idle(p)
    shot(win, 'move')
    assert [r['kq'] for r in p.model.rows if r['src']] == ['Xong'], (p.model.rows, SAID)
    assert tree(tmp_path / 'o') == ['P1/HS01.pdf'] and tree(tmp_path / 'n') == ['P1/HS02.pdf']
    p.undo()
    idle(p)
    assert tree(tmp_path / 'n') == before


def test_tree(win, tmp_path):
    from hosopdf.ui.pages_batch import LevelDialog
    p = go(win, 'tree')
    put(tmp_path / 'n', 'HD 12/a.pdf', 'Khac/b.pdf')
    W.CFG.put(tree={'whole': True, 'levels': [{'src': 'folder', 'nomatch': 'unknown', 'unknown': 'KHÁC', 'rules': [{'keys': 'HD', 'folder': 'HỢP ĐỒNG'}]}]})
    d = LevelDialog(p)
    d.add()
    d.remove()
    d.pull()
    assert d.cfg == W.CFG['tree']
    d.show()
    if os.environ.get('HOSOPDF_SHOTS'):
        d.grab().save(os.environ['HOSOPDF_SHOTS'] + '/levels.png')
    d.close()
    p.src.set(str(tmp_path / 'n'))
    p.dst.set(str(tmp_path / 'o'))
    p.scan()
    idle(p)
    p.run()
    idle(p)
    shot(win, 'tree')
    assert tree(tmp_path / 'o') == ['HỢP ĐỒNG/HD 12/a.pdf', 'KHÁC/Khac/b.pdf']


def test_rename(win, tmp_path):
    p = go(win, 'rename')
    put(tmp_path / 'n', 'P1/QD 1.pdf', 'P1/BB 1.pdf')
    p.src.set(str(tmp_path / 'n'))
    p.rules.set([{'a': 'QD', 'b': 'Quyết định'}, {'a': '', 'b': ''}])
    p.lv.setText('1')
    p.scan()
    idle(p)
    assert [r['new'] for r in p.model.rows] == ['P1_BB 1.pdf', 'P1_Quyết định 1.pdf']
    p.model.setData(p.model.index(0, 2), 'P1_Quyết định 1.pdf', Qt.EditRole)
    assert p.model.rows[0]['tt'] == 'Lỗi: Trùng tên'
    p.model.setData(p.model.index(0, 2), 'Riêng.pdf', Qt.EditRole)
    shot(win, 'rename')
    p.run()
    idle(p)
    assert tree(tmp_path / 'n') == ['P1/P1_Quyết định 1.pdf', 'P1/Riêng.pdf']
    p.undo()
    idle(p)
    assert tree(tmp_path / 'n') == ['P1/BB 1.pdf', 'P1/QD 1.pdf']


def test_stop(win, tmp_path):
    p = go(win, 'auto')
    p.src.set(make(tmp_path / 'dai.pdf', [DOC1] * 24, scan=True))
    spin(lambda: any(p.pages))
    p.stop()
    t = time.time()
    idle(p)
    assert time.time() - t < 10 and any(x is None for x in p.pages) and 'chưa đọc' in SAID[-1]


def test_undo_dialog(win):
    d = M.UndoDialog(win)
    assert d.m.rows
    d.show()
    d.close()
