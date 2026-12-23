"""Các màn hàng loạt: trang trắng, PDF 2 lớp, đếm trang, chuyển file, phân cấp, đổi tên."""
import os
from collections import defaultdict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFileDialog, QLabel, QLineEdit, QPlainTextEdit, QSplitter, QTabWidget, QVBoxLayout, QWidget

from ..core import blank, common, count, files, jobs, journal, ocr, pdf, searchable
from . import theme
from .pages_pdf import SEP_MODES, blank_cfg, blank_opts, side, zoom_buttons
from .widgets import (CFG, SERVICE, Grid, Model, Page, PathBar, Table, Viewer, ask, button, check, combo, info, open_path, row, spin, warn, workers)

EXIST = [('skip', 'Bỏ qua'), ('rename', 'Thêm số'), ('overwrite', 'Ghi đè')]


def color(r, k):
    v = str(r.get(k, ''))
    if k in ('tt', 'kq', 'plan'):
        return theme.RED if v.startswith(('Lỗi', 'KHÔNG')) else theme.ORANGE if v.startswith(('Bỏ qua', 'Trùng', 'Đích', 'Đã', 'Chưa đạt', 'Chỉ trên')) else theme.GREEN if v.startswith('Xong') else None


class Batch(Page):
    """Quét → bảng xem trước → chạy trên các dòng được tick."""
    DST = True

    def __init__(self, key, cols, run_text='Thực hiện'):
        super().__init__()
        self.src = PathBar('Thư mục nguồn:', key + '_src', width=96)
        self.b_scan = button('Xem trước', self.scan, main=True)
        self.v.addLayout(row(self.src, self.b_scan, stretch=self.src))
        self.locks.append(self.b_scan)
        self.dst = None
        if self.DST:
            self.dst = PathBar('Thư mục đích:', key + '_dst', width=96)
            sp = QLabel()
            self.v.addLayout(row(self.dst, sp, stretch=self.dst))
            self.b_scan.setFixedWidth(120)
            sp.setFixedWidth(120)
        self.model = Model(cols, True, color=color)
        self.table = Table(self.model, True)
        self.b_run = button(run_text, self.run, main=True)

    def chosen(self):
        r = [x for x in self.model.rows if x.get('_on')]
        if not r:
            warn(self, 'Chưa có dòng nào được chọn. Bấm "Xem trước" rồi tick các dòng cần làm.')
        return r

    def foot(self, *b):
        a = QCheckBox('Chọn tất cả')
        a.setChecked(True)
        a.clicked.connect(lambda on: ([x.update(_on=on and x.get('_can', True)) for x in self.model.rows], self.model.refresh(), self.count_on()))
        self.v.addWidget(self.bar)
        self.v.addLayout(row(a, self.note, None, self.b_stop, *b, self.b_run))
        self.locks += [*b, self.b_run]
        self.model.checked.connect(self.count_on)

    def count_on(self):
        pass

    def results(self, rows):
        ok = sum(str(r['kq']).startswith('Xong') for r in rows)
        rest = len(rows) - ok
        self.model.refresh()
        info(self, f'Xong: {ok}' + (f'\nKhông làm hoặc lỗi: {rest} (xem cột Kết quả)' if rest else ''))


# ================================================================ Trang trắng hàng loạt
class BlankBatch(Batch):
    def __init__(self, kind):
        self.kind = kind
        self.title = {'split': 'Tách theo trang trắng hàng loạt', 'remove': 'Xoá trang trắng hàng loạt'}[kind]
        super().__init__('bb_' + kind, [('rel', 'File', 0), ('n', 'Số trang', 80), ('b', 'Trang trắng', 150), ('plan', 'Sẽ làm', 170), ('kq', 'Kết quả', 200)], 'Tách' if kind == 'split' else 'Xoá trang trắng')
        o = dict(blank_opts(self.replan))
        items = ['Trắng khi dưới', o['thr']]
        if kind == 'split':
            items += ['Tách khi có từ', o['min_run'], 'Trang trắng:', combo('bl_sep', SEP_MODES, 'drop', self.replan), check('bl_own', 'Mỗi file một thư mục', True, self.replan)]
        self.v.addLayout(row(*items, 'File đã có:', combo('bb_exist', EXIST, 'skip'), None))
        self.grid = Grid()
        sp = QSplitter(Qt.Vertical)
        sp.addWidget(self.table)
        sp.addWidget(side(row('Trang trắng của file đang chọn. Bấm vào trang để giữ lại', None, *zoom_buttons(self.grid)), self.grid))
        sp.setSizes([380, 260])
        self.v.addWidget(sp, 1)
        self.foot(button('Xuất Excel', self.excel))
        self.table.selectionModel().currentRowChanged.connect(lambda a, _: self.show_blank(a.row()))
        self.table.horizontalHeader().sortIndicatorChanged.connect(lambda *_: self.grid.set_items([]))
        self.grid.clicked.connect(self.keep)
        self.grid.opened.connect(lambda i: Viewer(self, self.grid.items, i).exec())
        self.cur = None

    def scan(self):
        if not self.need_dirs(self.src, self.dst):
            return
        root, dst, m = self.src.path(), self.dst.path(), CFG.get('bl_margin', 8)

        def work(ctx):
            rs = common.scan(root, {'.pdf'}, dst, ctx.stop)
            rows = [{'rel': r, 'n': 0, 'b': '', 'plan': '', 'kq': '', 'hist': [], 'keep': set(), '_on': False, '_can': False} for r in rs]
            # đếm trang trước để chia khối 40 trang
            tasks, owner = [], []

            def n_back(i, r, e):
                if e:
                    rows[i]['err'] = e
                else:
                    rows[i]['hist'] = [None] * r['n']
                    for a in range(0, r['n'], 40):
                        tasks.append((os.path.join(root, rs[i]), a, a + 40, m))
                        owner.append((i, a))
                ctx.progress(i + 1, len(rs), 'Mở file')

            def back(k, r, e):
                i, a = owner[k]
                if r:
                    rows[i]['hist'][a:a + 40] = r
                back.n += 1
                ctx.progress(back.n, len(tasks), 'Tìm trang trắng')
            back.n = 0
            jobs.run(pdf.info, [(os.path.join(root, r),) for r in rs], workers(), n_back, ctx.stop)
            jobs.run(blank.measure, tasks, workers(), back, ctx.stop)
            return None if ctx.cancel else rows

        def done(rows):
            if rows is not None:
                self.root = root
                self.model.set(rows)
                self.replan(True)
        self.grid.set_items([])
        self.start(work, done, text='Đang quét')

    def replan(self, first=False):
        if self.busy():
            return
        o, dst = blank_cfg(), self.dst.path()
        for r in self.model.rows:
            if r.get('err'):
                r.update(plan='Lỗi: ' + r['err'], parts=[], _on=False, _can=False)
                continue
            b = [blank.is_blank(h, o) for h in r['hist']]
            pl = blank.plan(self.kind, r['rel'], b, o, dst, r['keep'])
            r.update(n=len(b), blank=[i for i, x in enumerate(b) if x], plan=pl['text'], parts=pl['parts'], left=pl['left'], _can=bool(pl['parts']))
            r['b'] = common.fmt_ranges(r['blank'])
            if first:
                r['_on'] = r['_can']
        self.model.refresh()
        R = self.model.rows
        self.note.setText(f'File: <b>{len(R)}</b>   Số trang: <b>{sum(r["n"] for r in R)}</b>   Trang trắng: <b>{sum(len(r.get("blank", ())) for r in R)}</b>   Lỗi: <b>{sum("err" in r for r in R)}</b>')

    def show_blank(self, k):
        self.cur = r = self.model.rows[k] if 0 <= k < len(self.model.rows) else None
        self.grid.set_items([] if not r or not r.get('blank') else [
            {'f': os.path.join(self.root, r['rel']), 'p': i, 'cap': f'Trang {i + 1}', 'tag': 'Giữ lại' if i in r['keep'] else '', 'tag_c': theme.GREEN} for i in r['blank']])

    def keep(self, i):
        self.cur['keep'] ^= {self.grid.items[i]['p']}
        on = self.grid.items[i]['p'] in self.cur['keep']
        self.grid.items[i]['tag'] = 'Giữ lại' if on else ''
        self.grid.viewport().update()
        self.replan()

    def run(self):
        rows = self.chosen()
        if not rows or not self.need_dirs(self.src, self.dst):
            return
        self.replan()
        rows = [r for r in rows if r['parts']]
        mode, root = CFG.get('bb_exist', 'skip'), self.root

        def work(ctx):
            for r in rows:
                r['kq'], r['files'] = 'Đã dừng – chưa xử lý', []

            def back(i, r, e):
                x = rows[i]
                if e:
                    x['kq'] = 'Lỗi: ' + e
                else:
                    bad = [m for _, m in r if m]
                    x['files'] = [f for f, _ in r if f]
                    x['kq'] = f'Xong {len(x["files"])} file' if not bad else ('Lỗi: ' if not bad[0].startswith('Đã có') else 'Bỏ qua: ') + f'{bad[0]} ({len(bad)}/{len(r)} file)'
                back.n += 1
                ctx.progress(back.n, len(rows))
            back.n = 0
            jobs.run(pdf.split_file, [(os.path.join(root, r['rel']), r['parts'], mode) for r in rows], workers(), back, ctx.stop)
        self.start(work, lambda _: self.results(rows))

    def excel(self):
        last = 'Số file sau tách' if self.kind == 'split' else 'Số trang còn lại'
        self.export('trang_trang.xlsx', [('Trang trắng', ['STT', 'Thư mục', 'Tên file', 'Số trang', 'Số trang trắng', 'Trang trắng', last, 'Kế hoạch', 'Kết quả', 'File tạo ra'],
                    [[i, *os.path.split(r['rel']), r['n'], len(r.get('blank', ())), r['b'], r.get('left', 0), r['plan'], r['kq'], '\n'.join(r.get('files', ()))] for i, r in enumerate(self.model.rows, 1)], False)])


# ================================================================ PDF 2 lớp
class LayerPage(Batch):
    title = 'Tạo PDF 2 lớp hàng loạt'

    def __init__(self):
        super().__init__('p2', [('rel', 'File', 0), ('n', 'Trang', 60), ('scan', 'Trang scan', 85), ('co', 'Có chữ', 70), ('dpi', 'DPI', 90), ('mau', 'Màu', 90), ('grade', 'Đánh giá', 120), ('plan', 'Sẽ làm', 180), ('kq', 'Kết quả', 190)], 'Tạo PDF 2 lớp')
        langs = [(k, {'vie': 'Chính xác', 'vie_fast': 'Nhanh'}.get(k, k)) for k in sorted(ocr.models(), key=lambda k: (k != 'vie', k))]
        self.v.addLayout(row('OCR:', combo('ocr_lang', langs, 'vie'), combo('p2_ocr_dpi', [(200, '200 dpi'), (300, '300 dpi'), (400, '400 dpi')], 300),
                             'Trang đã có chữ:', combo('p2_old', [('bad', 'OCR lại nếu chữ hỏng'), ('all', 'OCR lại tất cả'), ('keep', 'Giữ nguyên')], 'bad', self.replan),
                             'Ngưỡng:', spin('p2_min', 72, 1200, 300, ' dpi', on=self.replan), combo('p2_low', [('ocr', 'Dưới ngưỡng vẫn làm'), ('skip', 'Dưới ngưỡng thì bỏ qua')], 'ocr', self.replan),
                             'File đã có:', combo('p2_exist', EXIST, 'skip'), None))
        self.v.addWidget(self.table, 1)
        self.foot(button('Xuất Excel', self.excel))

    def scan(self):
        if not self.need_dirs(self.src, self.dst):
            return
        root, dst = self.src.path(), self.dst.path()

        def work(ctx):
            rs = common.scan(root, {'.pdf'}, dst, ctx.stop)
            rows = [{'rel': r, 'n': 0, 'kq': '', '_on': False, '_can': False} for r in rs]

            def back(i, r, e):
                rows[i].update({'err': e} if e else {'inf': r})
                back.n += 1
                ctx.progress(back.n, len(rs), 'Kiểm tra')
            back.n = 0
            jobs.run(searchable.inspect, [(os.path.join(root, r),) for r in rs], workers(), back, ctx.stop)
            return None if ctx.cancel else rows

        def done(rows):
            if rows is not None:
                self.root = root
                self.model.set(rows)
                self.replan(True)
        self.start(work, done, text='Đang quét')

    def replan(self, first=False):
        if self.busy():
            return
        o = {'min_dpi': CFG.get('p2_min', 300), 'old': CFG.get('p2_old', 'bad'), 'low': CFG.get('p2_low', 'ocr')}
        for r in self.model.rows:
            if r.get('err'):
                r.update(plan='Lỗi: ' + r['err'], todo=[])
                continue
            t, todo, g = searchable.plan(r['inf'], o)
            ps = r['inf']['pages']
            d = [p['dpi'] for p in ps if p['scan']]
            r.update(n=len(ps), scan=len(d), co=sum(p['chars'] >= 15 for p in ps), dpi='' if not d else f'{min(d)}' if min(d) == max(d) else f'{min(d)}–{max(d)}',
                     lo=min(d or [0]), hi=max(d or [0]), low=sum(x < o['min_dpi'] for x in d), mau=', '.join(sorted({p['mau'] for p in ps if p['scan']})),
                     grade=g, plan=t, todo=todo, sig=r['inf']['signed'], _can=not t.startswith('Bỏ qua'))
            if first or not r['_can']:
                r['_on'] = r['_can']
        self.model.refresh()
        R = self.model.rows
        self.note.setText(f'File: <b>{len(R)}</b>   Cần OCR: <b>{sum(len(r["todo"]) for r in R)}</b> trang   Đã ký số: <b>{sum(bool(r.get("sig")) for r in R)}</b>   Lỗi: <b>{sum("err" in r for r in R)}</b>')

    def run(self):
        rows = self.chosen()
        if not rows or not self.need_dirs(self.src, self.dst):
            return
        sig = sum(bool(r['sig'] and r['todo']) for r in rows)
        if sig and not ask(self, f'{sig} file có chữ ký số. Chữ ký trong bản 2 lớp sẽ không còn hợp lệ, file gốc không đổi. Tiếp tục?'):
            return
        root, mode = self.root, CFG.get('p2_exist', 'skip')
        base = os.path.join(self.dst.path(), os.path.basename(os.path.normpath(root)) or 'PDF')
        lang, dpi, low = CFG.get('ocr_lang') or 'vie', CFG.get('p2_ocr_dpi', 300), CFG.get('low', True)

        def work(ctx):
            go = []
            for r in rows:
                r['kq'] = 'Đã dừng – chưa xử lý'
                r['out'] = common.resolve(os.path.join(base, r['rel']), mode)
                if r['out']:
                    go.append(r)
                else:
                    r['kq'] = 'Bỏ qua, đích đã có'
            tasks = [(r, r['todo'][a:a + 4]) for r in go for a in range(0, len(r['todo']), 4)]
            total, cnt = sum(len(t[1]) for t in tasks) + len(go), [0]
            left = {id(r): sum(t[0] is r for t in tasks) for r in go}
            got, errs = defaultdict(list), {}

            def finish(ready):
                def back(i, k, e):
                    ready[i]['kq'] = 'Lỗi: ' + e if e else 'Xong' + (f', {k} trang giữ chữ cũ' if k else '')
                    cnt[0] += 1
                    ctx.progress(cnt[0], total, 'Ghi file')
                jobs.run(searchable.assemble, [(os.path.join(root, r['rel']), r['out'], sorted(got.pop(id(r), []))) for r in ready], min(3, workers()), back, ctx.stop, low)
            finish([r for r in go if not r['todo']])

            # OCR theo từng đợt nhiều file, ghi xong đợt nào giải phóng bộ nhớ đợt đó
            k = 0
            while k < len(tasks) and not ctx.cancel:
                j = k
                while j < len(tasks) and (j - k < workers() * 12 or tasks[j][0] is tasks[j - 1][0] and j - k < 400):
                    j += 1
                part = tasks[k:j]

                def back(i, r, e):
                    o = part[i][0]
                    left[id(o)] -= 1
                    if e:
                        errs[id(o)] = e
                    else:
                        got[id(o)] += r
                    cnt[0] += len(part[i][1])
                    ctx.progress(cnt[0], total, 'OCR')
                jobs.run(searchable.recognize, [(os.path.join(root, r['rel']), pg, lang, dpi) for r, pg in part], workers(), back, ctx.stop, low)
                ready = [r for r in dict((id(t[0]), t[0]) for t in part).values() if left[id(r)] == 0]
                for r in ready:
                    if id(r) in errs:
                        r['kq'] = 'Lỗi: ' + errs[id(r)]
                finish([r for r in ready if id(r) not in errs])
                k = j
        self.start(work, lambda _: self.results(rows))

    def excel(self):
        R = self.model.rows
        m = CFG.get('p2_min', 300)
        self.export('pdf_2_lop.xlsx', [
            ('Chi tiết', ['STT', 'Thư mục', 'Tên file', 'Số trang', 'Trang scan', 'Trang đã có chữ', 'DPI thấp nhất', 'DPI cao nhất', 'Chế độ màu', 'Đánh giá', f'Trang dưới {m} dpi', 'Trang OCR', 'Đã ký số', 'Kế hoạch', 'Kết quả', 'File đích'],
             [[i, *os.path.split(r['rel']), r['n'], r.get('scan', 0), r.get('co', 0), r.get('lo', 0), r.get('hi', 0), r.get('mau', ''), r.get('grade', ''), r.get('low', 0), len(r['todo']), 'Có' if r.get('sig') else '', r['plan'], r['kq'], r.get('out') or ''] for i, r in enumerate(R, 1)], False),
            ('Tổng hợp', ['Mục', 'Số lượng'], [['File', len(R)], ['Trang', sum(r['n'] for r in R)], ['Trang scan', sum(r.get('scan', 0) for r in R)], ['File đạt', sum(r.get('grade') == 'Đạt' for r in R)], ['File chưa đạt', sum(r.get('grade') == 'Chưa đạt' for r in R)], ['File lỗi', sum('err' in r for r in R)]], False)])


# ================================================================ Đếm trang
class CountPage(Page):
    title = 'Đếm trang PDF'
    COLS = [('n', 'Số trang', 85), ('nho', 'Nhỏ hơn A4', 95), ('a4', 'A4', 70), ('a3', 'A3', 70), ('lon', 'Khổ lớn', 75), ('qd', 'Quy ra A4', 90)]

    def __init__(self):
        super().__init__()
        self.src = PathBar('Chọn thư mục PDF:', 'ct_src')
        b = button('Đếm', self.count, main=True)
        self.v.addLayout(row(self.src, b, stretch=self.src))
        self.find = QLineEdit()
        self.find.setPlaceholderText('Lọc theo tên, cách nhau bằng ;')
        self.find.setFixedWidth(240)
        self.find.textChanged.connect(self.show_rows)
        self.v.addLayout(row(self.find, 'Gộp:', combo('ct_lv', [(0, 'Từng thư mục'), (1, 'Cấp 1'), (2, 'Cấp 2'), (3, 'Cấp 3')], 0, self.show_rows), 'A3 =', spin('ct_a3', 1, 4, 2, ' trang A4', on=self.show_rows),
                             None, check('ct_dpi', 'Xem DPI'), check('ct_cloud', 'Tải cả file chỉ có trên OneDrive')))
        self.tabs = QTabWidget()
        self.m_dir = Model([('rel', 'Thư mục', 0), ('f', 'Số file', 80)] + self.COLS)
        self.m_file = Model([('rel', 'File', 0)] + self.COLS + [('dpi', 'DPI', 90)])
        self.m_err = Model([('rel', 'File', 0), ('err', 'Lỗi', 420)])
        for m, t in ((self.m_dir, 'Thư mục'), (self.m_file, 'File'), (self.m_err, 'Lỗi')):
            tb = Table(m, True)
            tb.doubleClicked.connect(lambda ix, m=m: open_path(os.path.join(self.root, m.rows[ix.row()]['rel'])))
            self.tabs.addTab(tb, t)
        self.v.addWidget(self.tabs, 1)
        self.footer(button('Xuất Excel', self.excel))
        self.locks.append(b)
        self.rows, self.root = [], ''

    def count(self):
        if not self.need_dirs(self.src):
            return
        root, dpi, cloud = self.src.path(), CFG.get('ct_dpi', False), CFG.get('ct_cloud', False)

        def work(ctx):
            rs = common.scan(root, {'.pdf'}, stop=ctx.stop)
            db, rows, todo = count.Cache(), [], []
            for r in rs:
                p, x = os.path.join(root, r), {'rel': r}
                rows.append(x)
                try:
                    c = db.get(p, dpi)
                    if c:
                        x['c'] = c
                    elif not cloud and count.cloud_only(p):
                        x['err'] = 'Chỉ có trên OneDrive, chưa tải về máy'
                    else:
                        todo.append(x)
                except OSError as e:
                    x['err'] = pdf.err_text(e)

            def back(i, r, e):
                todo[i].update({'err': e} if e else {'c': r})
                if r:
                    try:
                        db.put(os.path.join(root, todo[i]['rel']), r)
                    except OSError:
                        pass
                back.n += 1
                ctx.progress(len(rs) - len(todo) + back.n, len(rs), 'Đang đếm')
            back.n = 0
            jobs.run(count.count_file, [(os.path.join(root, x['rel']), dpi) for x in todo], workers(), back, ctx.stop)
            db.close()
            for x in rows:
                if 'c' not in x:
                    x.setdefault('err', 'Đã dừng, chưa đếm')
            return rows

        def done(rows):
            self.rows, self.root = rows, root
            self.show_rows()
        self.start(work, done, text='Đang quét')

    def show_rows(self, *_):
        ks = [common.unicodedata.normalize('NFC', k.strip()).casefold() for k in self.find.text().split(';') if k.strip()]
        R = [r for r in self.rows if not ks or any(k in common.unicodedata.normalize('NFC', r['rel']).casefold() for k in ks)]
        a3, lv, fs, ds = CFG.get('ct_a3', 2), CFG.get('ct_lv', 0), [], {}
        for r in R:
            if 'c' not in r:
                continue
            c = r['c']
            x = {'rel': r['rel'], **{k: c[k] for k in ('n', 'nho', 'a4', 'a3', 'lon')}, 'qd': count.a4_total(c, a3),
                 'dpi': '' if not c['scan'] else str(c['dpi_min']) if c['dpi_min'] == c['dpi_max'] else f'{c["dpi_min"]}–{c["dpi_max"]}'}
            fs.append(x)
            d = os.path.dirname(r['rel'])
            d = os.sep.join(d.split(os.sep)[:lv]) if lv else d
            t = ds.setdefault(d, {'rel': d or '.', 'f': 0, **{k[0]: 0 for k in self.COLS}})
            t['f'] += 1
            for k, *_ in self.COLS:
                t[k] += x[k]
        es = [r for r in R if 'err' in r]
        self.m_dir.set(list(ds.values()))
        self.m_file.set(fs)
        self.m_err.set(es)
        for i, (t, m) in enumerate((('Thư mục', self.m_dir), ('File', self.m_file), ('Lỗi', self.m_err))):
            self.tabs.setTabText(i, f'{t} ({len(m.rows)})')
        s = lambda k: f'{sum(x[k] for x in fs):,}'.replace(',', '.')
        self.note.setText(f'File PDF: <b>{len(fs)}</b>   Số trang: <b>{s("n")}</b>   Quy ra A4: <b>{s("qd")}</b>   A3: <b>{s("a3")}</b>   Khổ lớn: <b>{s("lon")}</b>   File lỗi: <b>{len(es)}</b>')

    def excel(self):
        if not self.rows:
            return warn(self, 'Chưa đếm thư mục nào.')
        ks, hs = [c[0] for c in self.COLS], [c[1] for c in self.COLS]
        self.export('dem_trang.xlsx', [('Theo thư mục', ['Thư mục', 'Số file'] + hs, [[r['rel'], r['f']] + [r[k] for k in ks] for r in self.m_dir.rows], True),
                                       ('Theo file', ['File'] + hs + ['DPI'], [[r['rel']] + [r[k] for k in ks] + [r['dpi']] for r in self.m_file.rows], True),
                                       ('File lỗi', ['File', 'Lỗi'], [[r['rel'], r['err']] for r in self.m_err.rows], False)])


# ================================================================ Chuyển / chép
class FileBatch(Batch):
    """Phần chung của ba công cụ file: chạy có nhật ký và hoàn tác."""
    TOOL = ''

    def undo_button(self):
        self.last = None
        self.b_undo = button('Hoàn tác', self.undo)
        self.b_undo.setEnabled(False)
        return self.b_undo

    def go(self, rows, call):
        """call(journal, ctx) → danh sách kết quả theo rows."""
        def work(ctx):
            j = journal.Journal(self.TOOL)
            try:
                res = call(j, ctx)
            finally:
                j.close()
            return res, j.path if j.seq else None

        def done(x):
            for r, k in zip(rows, x[0]):
                r['kq'] = k
                if k.startswith('Xong'):
                    r['_on'] = r['_can'] = False
            self.last = x[1]
            self.b_undo.setEnabled(bool(x[1]))
            self.results(rows)
        self.start(work, done)

    def undo(self):
        if not self.last or not ask(self, 'Hoàn tác lần chạy vừa rồi?'):
            return
        p, self.last = self.last, None
        self.start(lambda ctx: journal.undo(p, ctx.progress), self.undone, text='Đang hoàn tác')

    def undone(self, r):
        self.b_undo.setEnabled(False)
        show_undo(self, r)
        self.scan()


def show_undo(w, r):
    ok, bad = r
    info(w, f'Đã trả lại {ok} file.' + (f'\nKhông trả được {len(bad)} file:\n' + '\n'.join(f'{os.path.basename(a)}: {b}' for a, b in bad[:12]) if bad else ''))


class ListPage(FileBatch):
    title = 'Di chuyển / copy theo danh sách'
    TOOL = 'Di chuyển / copy theo danh sách'

    def __init__(self):
        super().__init__('mv', [('ten', 'Tên cần tìm', 200), ('src', 'File tìm thấy', 0), ('dst', 'Nơi đến', 330), ('tt', 'Trạng thái', 130), ('kq', 'Kết quả', 150)])
        self.v.addLayout(row(combo('mv_op', [('copy', 'Copy'), ('move', 'Di chuyển')], 'copy'), 'So tên:', combo('mv_kind', [('noext', 'Đúng tên, không kể đuôi'), ('ext', 'Đúng cả đuôi'), ('contains', 'Có chứa')], 'noext'),
                             'Giữ', spin('mv_lv', 0, 20, 3, ' cấp thư mục cuối'), 'File đã có:', combo('mv_exist', EXIST, 'skip'), None))
        self.names = QPlainTextEdit()
        self.names.setPlaceholderText('Mỗi dòng một tên file')
        sp = QSplitter()
        sp.addWidget(side(row('Danh sách tên', None, button('Mở file…', self.load_names)), self.names, width=230))
        sp.addWidget(self.table)
        sp.setSizes([260, 950])
        self.v.addWidget(sp, 1)
        self.foot(button('Xuất Excel', self.excel), self.undo_button())

    def load_names(self):
        p, _ = QFileDialog.getOpenFileName(self, 'Mở danh sách', '', 'Danh sách (*.txt *.csv *.xlsx)')
        if p:
            try:
                self.names.setPlainText('\n'.join(r[0].strip() for r in files.read_table(p) if r and r[0].strip()))
            except Exception as e:
                warn(self, pdf.err_text(e))

    def scan(self):
        if not self.need_dirs(self.src, self.dst):
            return
        ns = self.names.toPlainText().splitlines()
        if not any(n.strip() for n in ns):
            return warn(self, 'Chưa có danh sách tên.')
        a = (self.src.path(), self.dst.path(), ns, CFG.get('mv_kind', 'noext'), CFG.get('mv_lv', 3), self.dst.path())

        def done(rows):
            for r in rows:
                r['_can'] = r['tt'] in ('Sẵn sàng', 'Đích đã có')
                r['_on'], r['kq'] = r['_can'], ''
            self.root = a[0]
            self.model.set(rows)
            self.note.setText(f'Tìm thấy: <b>{sum(bool(r["src"]) for r in rows)}</b>   Không thấy: <b>{sum(not r["src"] for r in rows)}</b>')
        self.start(lambda ctx: files.plan_list(*a, ctx.stop), done, text='Đang tìm')

    def run(self):
        rows = [r for r in self.chosen() if r['src'] and r['dst']]
        op, mode, root = CFG.get('mv_op', 'copy'), CFG.get('mv_exist', 'skip'), getattr(self, 'root', '')
        if rows and ask(self, f'{"Copy" if op == "copy" else "Di chuyển"} {len(rows)} file?'):
            self.go(rows, lambda j, ctx: files.run_list(root, rows, op, mode, j, ctx.progress, ctx.stop))

    def excel(self):
        self.export('danh_sach_file.xlsx', [('File', ['Tên nhập vào', 'Trạng thái', 'File nguồn', 'File đích', 'Kết quả'], [[r['ten'], r['tt'], r['src'], r['dst'], r['kq']] for r in self.model.rows], False)])


# ================================================================ Phân cấp
class LevelDialog(QDialog):
    """Cấu hình các cấp thư mục."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Quy tắc phân cấp')
        self.resize(640, 520)
        self.cfg = common.json.loads(common.json.dumps(CFG['tree']))
        self.tabs = QTabWidget()
        self.whole = QCheckBox('Khớp nguyên từ')
        self.whole.setChecked(self.cfg['whole'])
        v = QVBoxLayout(self)
        v.addLayout(row(button('Thêm cấp', self.add), button('Xoá cấp', self.remove), self.whole, None, button('Mở bộ mẫu…', self.load), button('Lưu bộ mẫu…', self.save)))
        v.addWidget(self.tabs, 1)
        t = QLabel('* là một cụm chữ hoặc số, # là một chữ số. Trong tên thư mục, {khop} là phần chữ khớp với *.')
        t.setObjectName('sub')
        t.setWordWrap(True)
        v.addWidget(t)
        v.addLayout(row(None, button('Đóng', self.reject), button('Dùng', self.ok, main=True)))
        self.build()

    def build(self):
        self.tabs.clear()
        self.ed = []
        for k, lv in enumerate(self.cfg['levels'], 1):
            s, n, u, m = QComboBox(), QComboBox(), QLineEdit(lv.get('unknown') or 'CHƯA PHÂN LOẠI'), Model([('keys', 'Cụm cần tìm (cách nhau bằng ;)', 0), ('folder', 'Tên thư mục', 230)], editable=('keys', 'folder'))
            for a, b in (('folder', 'Tên thư mục hồ sơ'), ('file', 'Tên file bên trong'), ('both', 'Cả hai')):
                s.addItem(b, a)
            for a, b in (('unknown', 'Đưa vào thư mục'), ('skip', 'Bỏ cấp này'), ('error', 'Báo lỗi')):
                n.addItem(b, a)
            s.setCurrentIndex(s.findData(lv['src']))
            n.setCurrentIndex(n.findData(lv['nomatch']))
            m.set([dict(r) for r in lv['rules']] + [{'keys': '', 'folder': ''}])
            m.checked.connect(lambda m=m: m.rows[-1]['keys'] and m.set(m.rows + [{'keys': '', 'folder': ''}]))
            w = QWidget()
            x = QVBoxLayout(w)
            x.addLayout(row('Tìm trong:', s, 'Không khớp:', n, u, stretch=u))
            x.addWidget(Table(m), 1)
            self.tabs.addTab(w, f'Cấp {k}')
            self.ed.append((s, n, u, m))

    def pull(self):
        self.cfg = {'whole': self.whole.isChecked(), 'levels': [{'src': s.currentData(), 'nomatch': n.currentData(), 'unknown': u.text().strip(),
                    'rules': [{'keys': r['keys'], 'folder': r['folder']} for r in m.rows if r['keys'].strip() and r['folder'].strip()]} for s, n, u, m in self.ed]}

    def add(self):
        self.pull()
        self.cfg['levels'].append({'src': 'folder', 'nomatch': 'unknown', 'unknown': '', 'rules': []})
        self.build()
        self.tabs.setCurrentIndex(self.tabs.count() - 1)

    def remove(self):
        self.pull()
        if len(self.cfg['levels']) > 1:
            del self.cfg['levels'][self.tabs.currentIndex()]
            self.build()

    def load(self):
        p, _ = QFileDialog.getOpenFileName(self, 'Mở bộ mẫu', CFG.get('mau_dir', ''), 'Bộ mẫu (*.json)')
        c = common.read_json(p) if p else None
        try:
            if c:
                for lv in c['levels']:
                    files.compile_level(lv, True), lv['src'], lv['nomatch']
                self.cfg = {'whole': c.get('whole', True), 'levels': c['levels']}
                self.build()
        except (KeyError, TypeError, AttributeError):
            c = None
        if p and not c:
            warn(self, 'File này không phải bộ mẫu phân cấp.')

    def save(self):
        p, _ = QFileDialog.getSaveFileName(self, 'Lưu bộ mẫu', os.path.join(CFG.get('mau_dir', ''), 'phan_cap.json'), 'Bộ mẫu (*.json)')
        if p:
            self.pull()
            CFG.put(mau_dir=os.path.dirname(p))
            common.write_json(p, self.cfg)

    def ok(self):
        self.pull()
        CFG.put(tree=self.cfg)
        self.accept()


class TreePage(FileBatch):
    title = 'Phân cấp thư mục'
    TOOL = 'Phân cấp thư mục'

    def __init__(self):
        CFG.setdefault('tree', {'whole': True, 'levels': [{'src': 'folder', 'nomatch': 'unknown', 'unknown': 'CHƯA PHÂN LOẠI', 'rules': []}]})
        super().__init__('og', [('src', 'Hồ sơ', 0), ('dst', 'Nơi đến', 460), ('tt', 'Trạng thái', 170), ('kq', 'Kết quả', 180)])
        self.v.addLayout(row(button('Quy tắc phân cấp…', self.rules), combo('og_op', [('copy', 'Copy'), ('move', 'Di chuyển')], 'copy'),
                             'Thư mục đã có:', combo('og_exist', [('skip', 'Bỏ qua'), ('merge', 'Gộp, giữ file cũ'), ('rename', 'Thêm số')], 'skip'), None))
        self.v.addWidget(self.table, 1)
        self.foot(button('Xuất Excel', self.excel), self.undo_button())

    def rules(self):
        if LevelDialog(self).exec() and self.model.rows:
            self.scan()

    def scan(self):
        if not self.need_dirs(self.src, self.dst):
            return
        if not any(lv['rules'] for lv in CFG['tree']['levels']):
            return self.rules() if ask(self, 'Chưa có quy tắc phân cấp. Nhập ngay?') else None
        a = (os.path.abspath(self.src.path()), self.dst.path(), CFG['tree'], self.dst.path())

        def done(x):
            rows, loose = x
            for r in rows:
                r['_can'] = r['tt'] in ('Sẵn sàng', 'Đích đã có')
                r['_on'], r['kq'] = r['_can'], ''
            self.root = a[0]
            self.model.set(rows)
            self.note.setText(f'Hồ sơ: <b>{len(rows)}</b>   Sẵn sàng: <b>{sum(r["tt"] == "Sẵn sàng" for r in rows)}</b>' + (f'   File ngay ở thư mục nguồn, không xử lý: <b>{loose}</b>' if loose else ''))
        self.start(lambda ctx: files.plan_tree(*a), done, text='Đang quét')

    def run(self):
        rows = [r for r in self.chosen() if r['dst']]
        op, mode, root = CFG.get('og_op', 'copy'), CFG.get('og_exist', 'skip'), getattr(self, 'root', '')
        if rows and ask(self, f'{"Copy" if op == "copy" else "Di chuyển"} {len(rows)} hồ sơ?'):
            self.go(rows, lambda j, ctx: files.run_tree(root, rows, op, mode, j, ctx.progress, ctx.stop))

    def excel(self):
        n = max([len(r['cap']) for r in self.model.rows] or [0])
        self.export('phan_cap.xlsx', [('Hồ sơ', ['Hồ sơ'] + [f'Cấp {i + 1}' for i in range(n)] + ['Nơi đến', 'Trạng thái', 'Kết quả'], [[r['src'], *r['cap'], r['dst'], r['tt'], r['kq']] for r in self.model.rows], False)])


# ================================================================ Đổi tên
class RenamePage(FileBatch):
    title = 'Đổi tên hàng loạt'
    TOOL = 'Đổi tên hàng loạt'

    def __init__(self):
        super().__init__('rn', [('dir', 'Thư mục', 150), ('old', 'Tên hiện tại', 0), ('new', 'Tên mới', 270), ('tt', 'Trạng thái', 140), ('kq', 'Kết quả', 100)], 'Đổi tên')
        self.model.editable = {'new'}
        self.model.checked.connect(self.edited)
        self.copy = check('rn_copy', 'Chép ra thư mục đích, không đổi file gốc', False, self.toggle)
        self.rules = Model([('a', 'Tìm', 120), ('b', 'Thay bằng', 0)], editable=('a', 'b'))
        self.rules.set([dict(r) for r in CFG.get('rn_rules', [])] + [{'a': '', 'b': ''}])
        self.rules.checked.connect(lambda: self.rules.rows[-1]['a'] and self.rules.set(self.rules.rows + [{'a': '', 'b': ''}]))
        self.v.addLayout(row('So khớp:', combo('rn_kind', [('token', 'Nguyên từ'), ('contains', 'Có chứa'), ('exact', 'Cả tên')], 'token'), check('rn_case', 'Phân biệt hoa thường', True), self.copy, None))
        self.lv = QLineEdit(CFG.get('rn_lv', ''))
        self.lv.setPlaceholderText('1, 2')
        self.lv.setFixedWidth(70)
        self.sep = QLineEdit(CFG.get('rn_sep', '_'))
        self.sep.setFixedWidth(40)
        self.v.addLayout(row('Thêm tên thư mục vào đầu, cấp:', self.lv, 'đếm từ', combo('rn_from', [('root', 'thư mục nguồn xuống'), ('file', 'file lên')], 'root'), 'nối bằng', self.sep, check('rn_only', 'Chỉ file có khớp', False), None))
        t = Table(self.rules)
        sp = QSplitter()
        sp.addWidget(side(row('Quy tắc thay', None, button('Mở file…', self.load_rules), button('Xoá hết', lambda: self.rules.set([{'a': '', 'b': ''}]))), t, width=280))
        sp.addWidget(self.table)
        sp.setSizes([300, 920])
        self.v.addWidget(sp, 1)
        self.foot(button('Xuất Excel', self.excel), self.undo_button())
        self.toggle()

    def toggle(self):
        self.dst.setEnabled(CFG.get('rn_copy', False))

    def load_rules(self):
        p, _ = QFileDialog.getOpenFileName(self, 'Mở bảng quy tắc', '', 'Bảng (*.xlsx *.csv *.txt)')
        if p:
            try:
                self.rules.set([{'a': r[0], 'b': r[1] if len(r) > 1 else ''} for r in files.read_table(p) if r and r[0]] + [{'a': '', 'b': ''}])
            except Exception as e:
                warn(self, pdf.err_text(e))

    def scan(self):
        cp = CFG.get('rn_copy', False)
        if not self.need_dirs(self.src, self.dst if cp else None):
            return
        rs = [{'a': r['a'], 'b': r['b']} for r in self.rules.rows if r['a']]
        bad = next((b['b'] for b in rs if common.re.search(r'[\\/:*?"<>|]', b['b'])), None)
        if bad:
            return warn(self, f'"{bad}" có ký tự không dùng được trong tên file.')
        CFG.put(rn_rules=rs, rn_lv=self.lv.text(), rn_sep=self.sep.text())
        lv = [int(x) for x in common.re.findall(r'\d+', self.lv.text())]
        if not rs and not lv:
            return warn(self, 'Chưa có quy tắc đổi tên.')
        fn = files.compile_rules([(r['a'], r['b']) for r in rs], CFG.get('rn_kind', 'token'), CFG.get('rn_case', True))
        pre = {'levels': lv, 'from': CFG.get('rn_from', 'root'), 'sep': self.sep.text(), 'join': self.sep.text(), 'only': CFG.get('rn_only', False)} if lv else None
        root, dst = self.src.path(), self.dst.path() if cp else None

        def done(rows):
            self.root, self.to = root, dst
            self.fill(rows)
        self.start(lambda ctx: files.plan_rename(root, fn, pre, None, ctx.stop, dst), done, text='Đang quét')

    def fill(self, rows):
        for r in rows:
            r['_can'] = r['tt'] == 'Sẵn sàng'
            r['_on'] = r['_can']
            r['kq'] = ''
        self.model.set(rows)
        self.summary()

    def summary(self):
        R = self.model.rows
        self.note.setText(f'File: <b>{len(R)}</b>   Sẽ đổi: <b>{sum(r["tt"] == "Sẵn sàng" for r in R)}</b>   Lỗi: <b>{sum(r["tt"].startswith("Lỗi") for r in R)}</b>')

    def edited(self):
        if not self.model.rows or self.busy():
            return
        old = [r['tt'] for r in self.model.rows]
        files.check_names(self.root, self.model.rows)
        for r, t in zip(self.model.rows, old):
            r['_can'] = r['tt'] == 'Sẵn sàng'
            r['_on'] = r['_can'] and (r.get('_on') or t != 'Sẵn sàng')
        self.model.refresh()
        self.summary()

    def run(self):
        rows = [r for r in self.chosen() if r['tt'] == 'Sẵn sàng']
        if rows and ask(self, f'Đổi tên {len(rows)} file?' if not self.to else f'Chép {len(rows)} file với tên mới?'):
            self.go(rows, lambda j, ctx: files.run_rename(self.root, rows, j, self.to, ctx.progress, ctx.stop))

    def excel(self):
        self.export('doi_ten.xlsx', [('Đổi tên', ['Thư mục', 'Tên hiện tại', 'Tên mới', 'Trạng thái', 'Kết quả'], [[r['dir'], r['old'], r['new'], r['tt'], r['kq']] for r in self.model.rows], False)])
