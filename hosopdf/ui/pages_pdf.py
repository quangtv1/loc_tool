"""Xử lý PDF cơ bản; tách theo trang trắng; tách / đặt tên văn bản bằng OCR."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QLabel, QLineEdit, QMenu, QSplitter, QTabWidget, QToolButton, QVBoxLayout, QWidget

from ..core import analyze, blank, common, edit, jobs, ocr, pdf, split
from . import theme
from .widgets import (CFG, SERVICE, Form, Grid, Model, Page, PathBar, Table, Viewer, ask, button, check, combo, info, open_path, row, spin, warn, workers)

SEP_MODES = [('drop', 'Bỏ trang trắng'), ('prev', 'Giữ ở cuối file trước'), ('next', 'Giữ ở đầu file sau')]


def side(*w, width=None):
    x = QWidget()
    v = QVBoxLayout(x)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(6)
    for i in w:
        v.addWidget(i, 1 if isinstance(i, (Table, Grid)) else 0) if isinstance(i, QWidget) else v.addLayout(i)
    if width:
        x.setMinimumWidth(width)
    return x


def zoom_buttons(grid):
    out = []
    for t, d in (('−', -30), ('+', 30)):
        b = QToolButton()
        b.setText(t)
        b.setToolTip('Thu nhỏ / phóng to ảnh trang (Ctrl + lăn chuột)')
        b.clicked.connect(lambda _=0, d=d: grid.zoom(d))
        out.append(b)
    return out


# ================================================================ Xử lý PDF cơ bản
class EditPage(Page):
    title = 'Xử lý PDF cơ bản'

    def __init__(self):
        super().__init__()
        self.files, self.pages, self.past, self.future, self.saved = [], [], [], [], True
        self.grid = Grid(drag=True)
        self.sel = QLineEdit()
        self.sel.setPlaceholderText('1-3, 5, 8-')
        self.sel.setFixedWidth(130)
        self.sel.returnPressed.connect(self.pick)
        B = lambda t, f, tip='': button(t, f, tip=tip)
        self.v.addLayout(row(B('Thêm file', self.add), '  ', B('Xoá', self.delete, 'Delete'), B('Xoay trái', lambda: self.rotate(-90), '['), B('Xoay phải', lambda: self.rotate(90), ']'),
                             B('Lên đầu', lambda: self.move_to(0)), B('Xuống cuối', lambda: self.move_to(len(self.pages))), '  ',
                             B('Hoàn tác', self.undo, 'Ctrl+Z'), B('Làm lại', self.redo, 'Ctrl+Y'), None, *zoom_buttons(self.grid)))
        self.v.addLayout(row('Chọn trang:', self.sel, B('Trang lẻ', lambda: self.parity(0)), B('Trang chẵn', lambda: self.parity(1)),
                             B('Tất cả', lambda: self.grid.select(range(len(self.pages)))), B('Đảo chọn', lambda: self.grid.select(set(range(len(self.pages))) - self.grid.sel)), None))
        self.v.addWidget(self.grid, 1)
        self.footer(button('Tách…', self.split), button('Lưu trang đã chọn…', lambda: self.save(True)), button('Lưu…', lambda: self.save(False), main=True))
        self.grid.sel_changed.connect(self.summary)
        self.grid.opened.connect(lambda i: Viewer(self, self.grid.items, i).exec())
        self.grid.moved.connect(self.move_to)
        for k, f in (('Ctrl+Z', self.undo), ('Ctrl+Y', self.redo), ('Delete', self.delete), ('[', lambda: self.rotate(-90)), (']', lambda: self.rotate(90)), ('Esc', lambda: self.grid.select(()))):
            QShortcut(QKeySequence(k), self.grid, f, context=Qt.WidgetShortcut)
        self.setAcceptDrops(True)
        self.show_pages()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.load([u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith('.pdf')])

    def add(self):
        fs, _ = QFileDialog.getOpenFileNames(self, 'Chọn PDF', CFG.get('edit_dir', ''), 'PDF (*.pdf)')
        if fs:
            CFG.put(edit_dir=os.path.dirname(fs[0]))
            self.load(fs)

    def load(self, fs):
        def work(ctx):
            out = []
            for k, f in enumerate(fs):
                try:
                    out.append((f, SERVICE.call(pdf.info, f)['n'], ''))
                except Exception as e:
                    out.append((f, 0, pdf.err_text(e)))
                ctx.progress(k + 1, len(fs))
            return out

        def done(rs):
            bad = [f'{os.path.basename(f)}: {e}' for f, n, e in rs if e]
            new = []
            for f, n, e in rs:
                if not e:
                    self.files.append(os.path.normpath(f))
                    new += [{'f': len(self.files) - 1, 'p': i, 'r': 0} for i in range(n)]
            if new:
                self.change(self.pages + new)
            if bad:
                warn(self, '\n'.join(bad))
        if fs:
            self.start(work, done, text='Đang mở')

    def change(self, pages, sel=()):
        self.past = (self.past + [self.pages])[-80:]
        self.future, self.pages, self.saved = [], pages, False
        self.show_pages(sel)

    def show_pages(self, sel=()):
        self.grid.set_items([{'f': self.files[p['f']], 'p': p['p'], 'r': p['r'], 'cap': f'{i + 1}', 'band': p['f'] if len(self.files) > 1 else None}
                             for i, p in enumerate(self.pages)], keep=True)
        self.grid.select(sel)

    def summary(self):
        n = len(self.grid.sel)
        self.note.setText(f'File: <b>{len({p["f"] for p in self.pages})}</b>   Số trang: <b>{len(self.pages)}</b>   Đang chọn: <b>{n}</b>')

    def undo(self):
        if self.past:
            self.future.append(self.pages)
            self.pages = self.past.pop()
            self.show_pages()

    def redo(self):
        if self.future:
            self.past.append(self.pages)
            self.pages = self.future.pop()
            self.show_pages()

    def delete(self):
        if self.grid.sel:
            self.change([p for i, p in enumerate(self.pages) if i not in self.grid.sel])

    def rotate(self, d):
        if self.grid.sel:
            self.change([{**p, 'r': (p['r'] + d) % 360} if i in self.grid.sel else p for i, p in enumerate(self.pages)], self.grid.sel)

    def move_to(self, k):
        s = sorted(self.grid.sel)
        if s:
            k -= sum(i < k for i in s)
            rest = [p for i, p in enumerate(self.pages) if i not in self.grid.sel]
            self.change(rest[:k] + [self.pages[i] for i in s] + rest[k:], range(k, k + len(s)))

    def pick(self):
        try:
            self.grid.select(common.parse_ranges(self.sel.text(), len(self.pages)))
        except ValueError as e:
            warn(self, str(e))

    def parity(self, r):
        self.grid.select(range(r, len(self.pages), 2))

    def save(self, only):
        pages = [self.pages[i] for i in sorted(self.grid.sel)] if only else self.pages
        if not pages:
            return warn(self, 'Chưa chọn trang nào.' if only else 'Chưa có trang nào.')
        p, _ = QFileDialog.getSaveFileName(self, 'Lưu PDF', self.files[pages[0]['f']], 'PDF (*.pdf)')
        if not p:
            return
        p = os.path.normpath(p if p.lower().endswith('.pdf') else p + '.pdf')
        over = [k for k, f in enumerate(self.files) if common.same_path(f, p)]

        def done(_):
            if over and not only:  # file đang mở vừa đổi nội dung: đọc lại từ đầu
                self.files, self.pages, self.past, self.future = [p], [{'f': 0, 'p': i, 'r': 0} for i in range(len(pages))], [], []
                self.grid.forget()
                self.show_pages()
            self.saved = self.saved or not only
            info(self, f'Đã lưu {len(pages)} trang.\n{p}')
        if over and only:
            return warn(self, 'Không ghi trang đã chọn đè lên file đang mở. Hãy đặt tên khác.')
        self.start(lambda ctx: SERVICE.call(edit.build, self.files, pages, p), done, text='Đang lưu')

    def split(self):
        if not self.pages:
            return warn(self, 'Chưa có trang nào.')
        kind = combo('edit_split', [('each', 'Mỗi trang một file'), ('n', 'Mỗi N trang'), ('range', 'Theo khoảng (1-3; 4-6)'), ('src', 'Theo file nguồn')])
        n, rg = spin('edit_n', 1, 9999, 2), QLineEdit()
        dst = PathBar('', 'edit_out')
        if not Form(self, 'Tách file', [('Cách tách', kind), ('N', n), ('Khoảng', rg), ('Lưu vào', dst)], 520).exec():
            return
        if not dst.path():
            return warn(self, 'Chưa chọn thư mục lưu.')
        k, P = kind.currentData(), self.pages
        try:
            groups = [[x] for x in P] if k == 'each' else [P[i:i + n.value()] for i in range(0, len(P), n.value())] if k == 'n' else \
                [[P[i] for i in common.parse_ranges(t, len(P))] for t in rg.text().split(';') if t.strip()] if k == 'range' else \
                [[x for x in P if x['f'] == f] for f in dict.fromkeys(x['f'] for x in P)]
        except ValueError as e:
            return warn(self, str(e))
        if not groups:
            return warn(self, 'Chưa nhập khoảng trang.')
        stem = lambda f: common.clean_name(os.path.splitext(os.path.basename(self.files[f]))[0])
        parts = [(os.path.join(dst.path(), f'{stem(g[0]["f"])}.pdf' if k == 'src' else f'{stem(P[0]["f"])}_{i:03d}.pdf'), g) for i, g in enumerate(groups, 1)]
        self.start(lambda ctx: SERVICE.call(edit.build_many, self.files, parts),
                   lambda r: (info(self, f'Đã tạo {len(r)} file.'), open_path(dst.path())), text='Đang tách')


# ================================================================ Tách theo trang trắng (một file)
def blank_opts(on, batch=False):
    return [('thr', spin('bl_thr', 0.0, 5.0, 0.05, ' % mực', 0.01, on)), ('min_run', spin('bl_run', 1, 4, 1, ' trang', on=on))]


def blank_cfg():
    return {'thr': CFG.get('bl_thr', .05), 'delta': CFG.get('bl_delta', 60), 'margin': CFG.get('bl_margin', 8), 'min_run': CFG.get('bl_run', 1),
            'sep_mode': CFG.get('bl_sep', 'drop'), 'lone': CFG.get('bl_lone', 'keep'), 'own_folder': CFG.get('bl_own', True)}


class BlankPage(Page):
    title = 'Tách theo trang trắng'

    def __init__(self):
        super().__init__()
        self.src = PathBar('File PDF:', 'bl_file', 'file')
        self.src.changed.connect(self.load)
        self.hist, self.force, self.cuts, self.names, self.segs, self.path = [], {}, set(), {}, [], ''
        o = dict(blank_opts(self.replan))
        self.v.addWidget(self.src)
        self.v.addLayout(row('Trắng khi dưới', o['thr'], 'Tách khi có từ', o['min_run'], 'Trang trắng:', combo('bl_sep', SEP_MODES, 'drop', self.replan), check('bl_lone_drop', 'Bỏ cả trang trắng lẻ', False, self.lone), None))
        self.grid = Grid()
        self.model = Model([('k', '#', 40), ('name', 'Tên file', 0), ('n', 'Trang', 60)], editable=('name',))
        self.table = Table(self.model)
        self.model.checked.connect(self.renamed)
        self.table.clicked.connect(lambda ix: self.jump(ix.row()))
        sp = QSplitter()
        sp.addWidget(side(self.table, width=260))
        sp.addWidget(side(row('Bấm trang để đổi tách / giữ, bấm khe giữa hai trang để cắt', None, *zoom_buttons(self.grid)), self.grid))
        sp.setSizes([320, 900])
        self.v.addWidget(sp, 1)
        self.footer(button('Tách', self.run, main=True))
        self.grid.clicked.connect(self.toggle)
        self.grid.gap.connect(self.cut)
        self.grid.opened.connect(lambda i: Viewer(self, self.grid.items, i, actions=[('Đổi tách / giữ', self.toggle), ('Cắt trước trang này', self.cut)]).exec())

    def lone(self):
        CFG.put(bl_lone='drop' if CFG.get('bl_lone_drop') else 'keep')
        self.replan()

    def load(self, p):
        self.hist, self.path = [], ''
        self.grid.set_items([])
        self.model.set([])
        if not p:
            return

        def work(ctx):
            n = SERVICE.call(pdf.info, p)['n']
            out = [None] * n
            tasks = [(p, a, a + 20, CFG.get('bl_margin', 8)) for a in range(0, n, 20)]

            def back(i, r, e):
                out[i * 20:i * 20 + 20] = r or [None] * min(20, n - i * 20)
                ctx.progress(min(n, back.n * 20 + 20), n, 'Đang đọc')
                back.n += 1
            back.n = 0
            jobs.run(blank.measure, tasks, min(4, workers(), len(tasks)), back, ctx.stop)
            return out

        def done(h):
            self.hist, self.path, self.force, self.cuts, self.names = h, p, {}, set(), {}
            self.replan(True)
        self.start(work, done, text='Đang đọc')

    def replan(self, first=False):
        if not self.hist:
            return
        o = blank_cfg()
        b = [blank.is_blank(h, o) for h in self.hist]
        self.segs, st = blank.segments(b, o, self.force, self.cuts)
        own = {i: k for k, s in enumerate(self.segs) for i in s}
        firsts = {s[0] for s in self.segs}
        self.grid.set_items([{'f': self.path, 'p': i, 'band': own.get(i), 'cut': i in firsts, 'off': i not in own,
                              'tag': {'s': 'Trang tách', 'b': 'Trắng'}.get(st[i], ''), 'tag_c': theme.RED if st[i] == 's' else '#888',
                              'tag2': 'tay' if i in self.force else ''} for i in range(len(b))], keep=not first)
        stem = os.path.splitext(os.path.basename(self.path))[0]
        self.model.set([{'k': k + 1, 'name': self.names.get(s[0], f'{stem}_{k + 1:03d}'), 'n': len(s), 'at': s[0]} for k, s in enumerate(self.segs)])
        self.note.setText(f'Số trang: <b>{len(b)}</b>   Trang trắng: <b>{sum(b)}</b>   File tách ra: <b>{len(self.segs)}</b>')

    def renamed(self):
        for r in self.model.rows:
            r['name'] = common.clean_name(r['name'])
            self.names[r['at']] = r['name']

    def jump(self, k):
        self.grid.select(self.segs[k], self.segs[k][0])
        self.grid.show_item(self.segs[k][0])

    def toggle(self, i):
        now = self.grid.items[i].get('tag') == 'Trang tách'
        if i in self.force:
            del self.force[i]
        else:
            self.force[i] = 'k' if now else 's'
        self.replan()

    def cut(self, i):
        self.cuts ^= {i}
        self.replan()

    def run(self):
        if not self.segs:
            return warn(self, 'Chưa mở file, hoặc file toàn trang trắng.')
        d = QFileDialog.getExistingDirectory(self, 'Lưu vào thư mục', CFG.get('bl_out') or os.path.dirname(self.path))
        if not d:
            return
        CFG.put(bl_out=d)
        used, parts = set(), []
        for r, s in zip(self.model.rows, self.segs):
            f = common.unique(os.path.join(d, common.clean_name(r['name']) + '.pdf'), used)
            used.add(os.path.normcase(f))
            parts.append((f, s))
        self.start(lambda ctx: SERVICE.call(pdf.split_file, self.path, parts), lambda r: self.finish(r, d), text='Đang tách')

    def finish(self, r, d):
        bad = [e for _, e in r if e]
        warn(self, f'{len(bad)} file lỗi: {bad[0]}') if bad else info(self, f'Đã tạo {len(r)} file.')
        open_path(d)


# ================================================================ Tách / đặt tên văn bản
def text_of(p):
    return {'ocr': 'OCR', 'text': 'Lớp chữ', 'text+ocr': 'Lớp chữ + OCR', 'loi': 'Lỗi OCR'}.get(p['how'], '') if p else 'Chưa đọc'


class DocPage(Page):
    TITLES = {'struct': 'Tách theo cấu trúc văn bản', 'rule': 'Tách theo vùng và ký tự', 'auto': 'OCR tự động tách và đặt tên'}

    def __init__(self, mode):
        super().__init__()
        self.mode, self.title = mode, self.TITLES[mode]
        self.path, self.pages, self.feats, self.manual, self.names, self.segs = '', [], [], {}, {}, []
        self.src = PathBar('File PDF:', 'doc_file', 'file')
        self.src.changed.connect(self.load)
        self.b_go = button('Phân tích', lambda: self.load(self.src.path()), main=True)
        self.v.addLayout(row(self.src, self.b_go, stretch=self.src))
        langs = [(k, {'vie': 'Chính xác', 'vie_fast': 'Nhanh'}.get(k, k)) for k in sorted(ocr.models(), key=lambda k: (k != 'vie', k))]
        self.tpl = QLineEdit(CFG.get('tpl_' + mode, split.NAME_DEFAULT[mode]))
        self.tpl.setMinimumWidth(190)
        self.tpl.setToolTip('Các phần dùng được: ' + ' '.join(split.NAME_VARS))
        self.tpl.editingFinished.connect(lambda: (CFG.put(**{'tpl_' + mode: self.tpl.text()}), self.replan()))
        opts = ['Đọc chữ:', combo('doc_src', [('auto', 'Tự động'), ('ocr', 'OCR mọi trang'), ('text', 'Chỉ lớp chữ')]), 'OCR:', combo('ocr_lang', langs, 'vie')]
        if mode == 'rule':
            CFG.setdefault('rules', [dict(r) for r in split.SAMPLE_RULES])
            opts += ['Khi khớp:', combo('rule_act', list(split.RULE_ACT.items()), 'start', self.replan), button('Quy tắc…', self.edit_rules)]
        else:
            opts += [check('doc_forms', 'Tách cả biểu mẫu', True, self.replan), check('doc_after', 'Tách trang sau văn bản đã kết thúc', True, self.replan)]
        self.v.addLayout(row(*opts, '  Tên file:', self.tpl, None))
        self.model = Model([('k', '#', 36), ('name', 'Tên văn bản', 0), ('n', 'Trang', 52), ('w', 'Cần xem', 150)], editable=('name',),
                           color=lambda r, k: theme.ORANGE if k == 'w' or (k == 'name' and r['w']) else None)
        self.model.checked.connect(self.renamed)
        self.table = Table(self.model)
        self.table.clicked.connect(lambda ix: self.jump(ix.row()))
        self.grid = Grid()
        sp = QSplitter()
        sp.addWidget(side(self.table, width=300))
        sp.addWidget(side(row('Bấm khe giữa hai trang để tách / nối, nhấp đúp để xem lớn', None, *zoom_buttons(self.grid)), self.grid))
        sp.setSizes([470, 760])
        self.v.addWidget(sp, 1)
        self.footer(button('Xuất Excel', self.excel), button('Tách', self.run, main=True))
        self.locks.append(self.b_go)
        self.grid.gap.connect(self.toggle)
        self.grid.opened.connect(self.view)
        self.grid.menu.connect(self.popup)

    # đọc
    def load(self, p):
        if not p or not os.path.isfile(p):
            return warn(self, 'Chưa chọn file PDF, hoặc file không còn.') if p else None
        o = (CFG.get('doc_src', 'auto'), CFG.get('ocr_lang') or 'vie', 200 if CFG.get('ocr_lang') == 'vie_fast' else 300)
        self.path, self.pages, self.manual, self.names, self.segs = p, [], {}, {}, []
        self.model.set([])

        def work(ctx):
            n = SERVICE.call(pdf.info, p)['n']
            ctx.item.emit(('n', n))
            cnt = [0]

            def page(i, pg):
                cnt[0] += 1
                ctx.item.emit((i, pg))
                ctx.progress(cnt[0], n, 'Đang đọc')
            return analyze.read_file(p, n, workers(), *o, on_page=page, stop=ctx.stop)

        def item(x):
            if x[0] == 'n':
                self.pages, self.feats = [None] * x[1], [None] * x[1]
                self.grid.forget()
                self.grid.set_items([{'f': p, 'p': i, 'off': True} for i in range(x[1])])
            else:
                i, pg = x
                self.pages[i], self.feats[i] = pg, analyze.features(pg)
                self.grid.items[i]['off'] = False
                self.grid.viewport().update()

        def done(r):
            self.replan()
            left = sum(x is None for x in r)
            bad = next((x['err'] for x in r if x and x['how'] == 'loi'), '')
            if bad:
                warn(self, f'Một số trang không đọc được: {bad}')
            elif left:
                info(self, f'Đã dừng, còn {left} trang chưa đọc.')
        self.start(work, done, item, 'Đang đọc')

    # chia văn bản
    def replan(self):
        if self.busy() or not self.pages or not any(self.pages):
            return
        n = len(self.pages)
        self.info, drop = None, set()
        if self.mode == 'rule':
            st, drop, self.info = split.by_rules(self.pages, CFG['rules'], CFG.get('rule_act', 'start'), self.manual)
            flag = [''] * n
        else:
            st, flag = split.auto(self.feats, {'forms': CFG.get('doc_forms', True), 'after': 'split' if CFG.get('doc_after', True) else 'prev'}, self.manual)
        self.flag, self.segs = flag, split.segments(st, drop)
        own = {i: k for k, s in enumerate(self.segs) for i in s}
        first = {s[0] for s in self.segs}
        items = []
        for i in range(n):
            f, hit = self.feats[i], self.info[i] if self.info else None
            tag = {'phuluc': 'Phụ lục', 'kem': 'Xem lại', 'matsau': 'Mặt sau ?'}.get(flag[i], '')
            if i in drop:
                tag = 'Phân cách'
            elif hit:
                tag = hit['code'] or 'Khớp'
            elif i in first and self.mode != 'rule':
                tag = 'Đầu ?' if flag[i] == 'weak' else 'Đầu'
            items.append({'f': self.path, 'p': i, 'band': own.get(i), 'cut': i in first, 'off': i in drop or f is None, 'tag': tag,
                          'tag_c': theme.ORANGE if flag[i] in ('weak', 'kem', 'matsau') else '#777' if flag[i] == 'phuluc' or i in drop else theme.BLUE,
                          'tag2': 'tay' if i in self.manual else 'Cuối' if f and f['end'] and self.mode != 'rule' else '',
                          'warn': flag[i] in ('weak', 'kem', 'matsau') or bool(self.pages[i] and self.pages[i]['how'] == 'loi'),
                          'hl': hit['line']['b'] if hit else None})
        self.grid.set_items(items, keep=True)
        names = split.make_names(self.tpl.text() or '{stt}', self.path, self.segs, self.feats, self.info, CFG.get('hold_so', True))
        rows = [{'k': k + 1, 'name': self.names.get(s[0], names[k]), 'n': len(s), 'w': '' if self.mode == 'rule' and not self.feats[s[0]] else
                 split.warnings(s, self.feats, flag, self.pages) if self.mode != 'rule' or '{so}' in self.tpl.text() else '', 'at': s[0]} for k, s in enumerate(self.segs)]
        self.model.set(rows)
        w = sum(bool(r['w']) for r in rows)
        self.note.setText(f'Số văn bản: <b>{len(rows)}</b>   Số trang: <b>{n}</b>' + (f'   <span style="color:{theme.ORANGE}">Cần xem lại: <b>{w}</b></span>' if w else ''))

    def renamed(self):
        for r in self.model.rows:
            v = common.clean_name(r['name'])
            if v != r['name'] or r['at'] in self.names or True:
                r['name'] = v
                self.names[r['at']] = v

    def jump(self, k):
        self.grid.select(self.segs[k], self.segs[k][0])
        self.grid.show_item(self.segs[k][0])

    def toggle(self, i):
        if self.busy() or not self.segs:
            return
        if i in self.manual:
            del self.manual[i]
        else:
            self.manual[i] = i not in {s[0] for s in self.segs}
        self.replan()

    def popup(self, i, pos):
        m = QMenu(self)
        m.addAction('Xem lớn', lambda: self.view(i))
        if i:
            m.addAction('Nối với trang trước' if self.grid.items[i].get('cut') else 'Tách từ trang này', lambda: self.toggle(i))
        m.exec(pos)

    def view(self, i):
        def extra(k):
            f, p = self.feats[k], self.pages[k]
            if not f:
                return 'Chưa đọc trang này'
            so = f['so'] or '—'
            w = split.WARN_SO.get(f['so_check'])
            rows = [('Đầu văn bản', 'Có' if self.grid.items[k].get('cut') else 'Không'), ('Loại', f['loai'] or '—'), ('Tên văn bản', f['title'] or '—'),
                    ('Số văn bản', so + (f'<br><span style="color:{theme.ORANGE}">{w}</span>' if w else '')), ('Cuối văn bản', 'Có' if f['end'] else 'Không'),
                    ('Nguồn chữ', text_of(p)), ('Độ rõ', f'{f["conf"]} %')]
            esc = lambda s: s.replace('&', '&amp;').replace('<', '&lt;')
            return '<table cellpadding=3>' + ''.join(f'<tr><td style="color:{theme.SUB}">{a}</td><td><b>{b}</b></td></tr>' for a, b in rows) + '</table><hr>' + \
                '<br>'.join(esc(l['t']) for l in p['lines'][:60])
        Viewer(self, self.grid.items, i, extra, [('Tách / nối tại trang này', lambda k: k and self.toggle(k))]).exec()

    # quy tắc
    def edit_rules(self):
        from .rules import RulesDialog
        sel = min(self.grid.sel) if self.grid.sel else 0
        if RulesDialog(self, self.path, self.pages, sel).exec():
            self.replan()

    # ghi
    def excel(self):
        if not self.segs:
            return warn(self, 'Chưa phân tích file nào.')
        rows = []
        for r, s in zip(self.model.rows, self.segs):
            f = self.feats[s[0]] or {}
            rows.append([r['k'], r['name'] + '.pdf', s[0] + 1, s[-1] + 1, len(s), f.get('title') or f.get('loai', ''), f.get('so', ''), r['w']])
        self.export('danh_sach_van_ban.xlsx', [('Văn bản', ['STT', 'Tên file', 'Từ trang', 'Đến trang', 'Số trang', 'Tên / loại văn bản', 'Số văn bản', 'Ghi chú'], rows, False)])

    def run(self):
        if not self.segs:
            return warn(self, 'Chưa phân tích file nào.')
        w = sum(bool(r['w']) for r in self.model.rows)
        if w and not ask(self, f'Còn {w} văn bản cần xem lại. Vẫn tách?'):
            return
        d = QFileDialog.getExistingDirectory(self, 'Lưu vào thư mục', CFG.get('doc_out') or os.path.dirname(self.path))
        if not d:
            return
        CFG.put(doc_out=d)
        used, parts = set(), []
        for r, s in zip(self.model.rows, self.segs):
            f = common.unique(os.path.join(d, common.clean_name(r['name']) + '.pdf'), used)
            used.add(os.path.normcase(f))
            parts.append((f, s))
        self.start(lambda ctx: SERVICE.call(pdf.split_file, self.path, parts), lambda r: BlankPage.finish(self, r, d), text='Đang tách')
