import json
import os
import time

import numpy as np
import pymupdf
import pytest
from helpers import QH, make, texts

from hosopdf.core import analyze as A, blank, common as C, count, edit, files, jobs, journal, ocr, pdf, searchable, split


def boom(x):
    if x == 3:
        os._exit(9)
    if x == 5:
        raise pdf.PdfError('hỏng')
    return x * 10


def slow(x):
    time.sleep(3)
    return x


def tree(d):
    return sorted(os.path.relpath(os.path.join(a, f), d).replace(os.sep, '/') for a, _, c in os.walk(d) for f in c)


def put(root, *names):
    for n in names:
        p = os.path.join(str(root), n)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'w', encoding='utf-8').write(n)


# ------------------------------------------------------------ chung
def test_ranges():
    assert C.parse_ranges('1-3,5,8-', 9) == [0, 1, 2, 4, 7, 8] and C.parse_ranges('3-1', 5) == [2, 1, 0]
    assert C.fmt_ranges([0, 1, 2, 4]) == '1-3, 5'
    for bad in ('0', '1-99', 'x', '-'):
        with pytest.raises(ValueError):
            C.parse_ranges(bad, 9)


def test_names(tmp_path):
    assert C.clean_name('a/b:c?. ') == 'a_b_c_' and C.clean_name('CON.txt') == '_CON.txt' and C.bad_name('AUX.pdf')
    put(tmp_path, 'a.pdf', 'a_1.pdf')
    assert C.unique(str(tmp_path / 'a.pdf')).endswith('a_2.pdf')


def test_scan_excludes_only_exact_folder(tmp_path):
    put(tmp_path, 'Dich/x.pdf', 'Dich2/y.pdf', 'a10.pdf', 'a2.pdf', 'Thumbs.db', '~$a.pdf')
    assert C.scan(str(tmp_path), {'.pdf'}, str(tmp_path / 'Dich')) == ['a2.pdf', 'a10.pdf', os.path.join('Dich2', 'y.pdf')]


def test_xlsx(tmp_path):
    from openpyxl import load_workbook
    C.write_xlsx(str(tmp_path / 'a.xlsx'), [('S', ['Tên', 'Số'], [['=1+1', 2], ['b\x01', 3]], True)])
    ws = load_workbook(tmp_path / 'a.xlsx').active
    assert ws['A2'].data_type == 's' and ws['B4'].value == '=SUM(B2:B3)'


def test_jobs_survive_crash():
    got = {}
    assert jobs.run(boom, [(i,) for i in range(8)], 3, lambda i, r, e: got.update({i: (r, e)})) == 8
    assert got[3][1] and got[5][1] == 'hỏng' and all(got[i] == (i * 10, None) for i in (0, 1, 2, 4, 6, 7))


def test_jobs_stop():
    t = time.time()
    n = jobs.run(slow, [(i,) for i in range(30)], 2, stop=lambda: time.time() - t > 1.5)
    assert n < 5 and time.time() - t < 6


# ------------------------------------------------------------ trang trắng
def test_segments():
    o = dict(blank.DEFAULT)
    b = [False, True, False, False, True, True, False]
    assert blank.segments(b, o)[0] == [[0], [2, 3], [6]]
    assert blank.segments(b, {**o, 'min_run': 2})[0] == [[0, 1, 2, 3], [6]]
    assert blank.segments(b, {**o, 'min_run': 2, 'lone': 'drop'})[0] == [[0, 2, 3], [6]]
    assert blank.segments(b, {**o, 'sep_mode': 'prev'})[0] == [[0, 1], [2, 3, 4, 5], [6]]
    assert blank.segments(b, {**o, 'sep_mode': 'next'})[0] == [[0], [1, 2, 3], [4, 5, 6]]
    assert blank.segments([False, True], {**o, 'sep_mode': 'next'})[0] == [[0, 1]]
    assert blank.segments(b, o, {1: 'k'}, {3})[0] == [[0, 1, 2], [3], [6]]


def test_blank_split_and_remove(tmp_path):
    src = make(tmp_path / 'a.pdf', [['Trang một'], [], ['Trang hai'], ['Trang ba']], scan=True)
    b = [blank.is_blank(h, blank.DEFAULT) for h in blank.measure(src, 0, 99)]
    assert b == [False, True, False, False]
    p = blank.plan('split', 'x/a.pdf', b, blank.DEFAULT, str(tmp_path / 'o'))
    assert [r[1] for r in pdf.split_file(src, p['parts'])] == ['', ''] and tree(tmp_path / 'o') == ['x/a/a_001.pdf', 'x/a/a_002.pdf']
    p = blank.plan('remove', 'a.pdf', b, blank.DEFAULT, str(tmp_path / 'r'))
    pdf.split_file(src, p['parts'])
    assert len(texts(tmp_path / 'r/a.pdf')) == 3 and blank.plan('remove', 'a.pdf', [True], blank.DEFAULT, 'z')['parts'] == []
    assert blank.plan('remove', 'a.pdf', b, blank.DEFAULT, 'z', keep={1})['text'] == 'Chép nguyên'


def test_bad_pdfs(tmp_path):
    (tmp_path / 'h.pdf').write_text('khong phai pdf')
    d = pymupdf.open()
    d.new_page()
    d.save(str(tmp_path / 'mk.pdf'), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw='x', owner_pw='y')
    for f in ('h.pdf', 'mk.pdf'):
        with pytest.raises(pdf.PdfError):
            pdf.open_pdf(str(tmp_path / f))


# ------------------------------------------------------------ sửa PDF
def test_edit(tmp_path):
    a, b = make(tmp_path / 'a.pdf', [['A1'], ['A2'], ['A3']]), make(tmp_path / 'b.pdf', [['B1']])
    d = pymupdf.open(a)
    d.set_toc([[1, 'Một', 1], [1, 'Ba', 3]])
    d.saveIncr()
    d.close()
    edit.build([a, b], [{'f': 1, 'p': 0}, {'f': 0, 'p': 2, 'r': 90}, {'f': 0, 'p': 0}], str(tmp_path / 'c.pdf'))
    assert texts(tmp_path / 'c.pdf') == ['B1', 'A3', 'A1'] and pymupdf.open(tmp_path / 'c.pdf')[1].rotation == 90
    edit.build([a], [{'f': 0, 'p': 2}, {'f': 0, 'p': 0}], a)  # ghi đè chính nó, giữ mục lục
    assert texts(a) == ['A3', 'A1'] and [t[1:] for t in pymupdf.open(a).get_toc()] == [['Một', 2], ['Ba', 1]]
    assert not [f for f in os.listdir(tmp_path) if f.endswith('.tmp')]


# ------------------------------------------------------------ nhận diện
def L(*t):
    return [{'t': x, 'b': [.1, .05 + .04 * i, .9, .07 + .04 * i]} for i, x in enumerate(t)]


def feat(lines, seal=None):
    return A.features({'lines': lines, 'seal': seal, 'ink': .9, 'dark': .05})


@pytest.mark.parametrize('t,so,chk', [
    ('Số: 123/QĐ-TGPL', '123/QĐ-TGPL', ''), ('Số: 123/QĐ–TGPL', '123/QĐ-TGPL', ''), ('Số: 123/QĐ - TGPL', '123/QĐ-TGPL', ''),
    ('Số: 45/TB - Hà Nội', '45/TB', ''), ('Số: 12/QĐÐ-UBND', '12/QĐ-UBND', ''), ('Số: 5/HĐĐ-VP', '5/HĐĐ-VP', ''),
    ('số 11555/UBND-VP ngày 12', '', ''), ('Số: #ð#1 /VPCP-QHQT', '', 'unread'), ('Số: 92/2020/TT-BTC', '92/2020/TT-BTC', ''),
    ('Số: 12/2024/NĐ-CP Hà Nội, ngày 1 tháng 2', '12/2024/NĐ-CP', ''), ('S0: 7/BB-HĐ', '7/BB-HĐ', '')])
def test_number(t, so, chk):
    assert A.find_number(L(t)) == (so, chk)


def test_number_confidence():
    w = lambda *a: [('k', 100 * i, 0, 50, 40, t, c) for i, (t, c) in enumerate(a)]
    assert A.words_to_lines(w(('Số:', 95), ('223', 90), ('/QĐ-TTg', 91)), 1000, 1000)[0]['sc'] == 50
    assert A.words_to_lines(w(('Số:', 60), ('92/2020/TT-BTC', 96)), 1000, 1000)[0]['sc'] == 96
    assert feat([{'t': 'Số: 4463/QĐ-TTg', 'b': [.1, .1, .4, .12], 'sc': 60}])['so_check'] == 'doubt'


def test_recipient_column():
    W = lambda *a: [('k', x, 700, 60, 30, t, 90) for x, t in a]
    ls = A.words_to_lines(W((50, 'Nơi'), (120, 'nhận:'), (650, 'GIÁM'), (720, 'ĐỐC')), 1000, 1000)
    assert [l['t'] for l in ls] == ['Nơi nhận:', 'GIÁM ĐỐC'] and A.features({'lines': ls})['ends'] == ['ky', 'noinhan']
    assert len(A.words_to_lines(W((50, 'Nơi'), (120, 'nhận:'), (190, 'VIỆN'), (260, 'TRƯỞNG')), 1000, 1000)) == 1


def test_type_and_title():
    f = feat(L(*QH, 'Số: 1/QĐ-SYT', 'QUYẾT ĐỊNH', 'Về việc phân công'))
    assert f['start'] and f['loai'] == 'QUYẾT ĐỊNH' and feat(L('QUYẾT ĐINH'))['loai'] == 'QUYẾT ĐỊNH'
    assert feat(L(*QH, 'ĐƠN YÊU CẦU', 'TRỢ GIÚP PHÁP LÝ', 'Kính gửi: Trung tâm'))['title'] == 'ĐƠN YÊU CẦU TRỢ GIÚP PHÁP LÝ'
    assert feat(L('Nội dung bình thường của trang hai'))['start'] is False
    assert feat(L('ĐẾN Ngày: 26/4/2020. QUYẾT ĐỊNH'))['loai'] == 'QUYẾT ĐỊNH' and feat(L('Căn cứ Luật số 11/2017 và QUYẾT ĐỊNH CHUNG'))['loai'] == ''
    assert feat(L('THÔNG TIN CHUNG VỀ HỒ SƠ'))['loai'] == ''


END = [{'t': 'Nơi nhận:', 'b': [.1, .8, .3, .82]}, {'t': 'GIÁM ĐỐC', 'b': [.6, .8, .8, .82]}]
QD = feat(L(*QH, 'Số: 123/QĐ-TGPL', 'QUYẾT ĐỊNH', 'Về việc phân công') + END)


@pytest.mark.parametrize('page,seal,starts', [
    (['DANH SÁCH', '(Kèm theo Quyết định số 123/QĐ-TGPL ngày 5 tháng 3 năm 2024)'], None, [0]),
    ([*QH, 'QUY CHẾ', '(Ban hành kèm theo Quyết định số: 123/QĐ-TGPL ngày 5/3/2024)'], None, [0]),
    (['DANH SÁCH', '(Kèm theo Quyết định số 9/QĐ-UBND ngày 5 tháng 3 năm 2024)'], None, [0, 1]),
    (['PHIẾU', '(Ban hành kèm theo Thông tư số 12/2018/TT-BTP)'], None, [0, 1]),
    (['Mẫu số 05', '(Ban hành kèm theo Quyết định số 123/QĐ-TGPL)', 'ĐƠN YÊU CẦU'], None, [0, 1]),
    ([*QH, 'Số: 7/TB-TGPL', 'THÔNG BÁO'], None, [0, 1]),
    (['STT Họ và tên', '1. Nguyễn Văn A'], [.4, .14, .08], [0]),
    (['ĐƠN ĐỀ NGHỊ', 'Tôi tên là'], [.4, .14, .08], [0, 1]),
    (['Nội dung khác không liên quan', 'tới văn bản trước'], None, [0, 1]),
    (['Nội dung khác', 'abc'], None, [0])])
def test_annex(page, seal, starts):
    st, _ = split.auto([QD, feat(L(*page), seal)])
    assert [i for i, s in enumerate(st) if s] == starts


def test_manual_and_warnings():
    f2 = feat(L('Trang hai của quyết định'))
    st, fl = split.auto([QD, f2], manual={1: False})
    assert st == [True, False] and split.segments(st) == [[0, 1]]
    bad = {**QD, 'so_check': 'doubt'}
    assert split.make_names('{stt}_{so}', 'a.pdf', [[0]], [bad]) == ['01']
    assert split.make_names('{stt}_{so}', 'a.pdf', [[0]], [bad], hold_doubt=False) == ['01_123-QĐ-TGPL']
    assert 'kiểm tra' in split.warnings([0], [bad], [''], [{'how': 'ocr'}])


def test_rules():
    P = [{'lines': L(*x)} for x in (['QUYẾT ĐỊNH số 1'], ['nội dung'], ['BIÊN BẢN họp'], ['Hồ sơ: HS-12'], ['Hồ sơ: HS-12'], ['Hồ sơ: HS-13'])]
    st, _, info = split.by_rules(P, split.SAMPLE_RULES)
    assert split.segments(st) == [[0, 1], [2, 3, 4, 5]] and info[2]['code'] == 'BB'
    st, drop, _ = split.by_rules(P, split.SAMPLE_RULES[1:2], 'sep')
    assert split.segments(st, drop) == [[0, 1], [3, 4, 5]]
    st, *_ = split.by_rules(P, [{'t': 'HS-##', 'code': 'H', 'm': 'pattern', 'reg': None}], 'group')
    assert split.segments(st) == [[0, 1, 2], [3, 4], [5]]
    assert split.rule_match({'t': 'QUYẾT ĐỊNH', 'm': 'starts', 'reg': [0, .5, 1, 1]}, P[0]['lines']) is None
    st, *_ = split.by_rules(P, split.SAMPLE_RULES[:1], 'end')
    assert split.segments(st) == [[0], [1, 2, 3, 4, 5]]


def test_names_unique():
    n = split.make_names('{ten_goc}_{loai}', '/x/12. HS01_abc.pdf', [[0], [1]], [QD, QD])
    assert n == ['12. HS01_abc_QUYETDINH', '12. HS01_abc_QUYETDINH_2']
    assert split.make_names('{ma_hs}', '/x/12. HS01_abc.pdf', [[0]], [QD]) == ['HS01']


def test_signature_text_ignored(tmp_path):
    d = pymupdf.open()
    p = d.new_page()
    p.insert_textbox((300, 20, 580, 120), 'Ký bởi: Cổng TTĐT\nEmail: a@b.vn\nThời gian ký: 01.01.2024 10:00:00', fontfile=C.resource('NotoSerif-Regular.ttf'), fontname='F')
    assert p.get_text().strip() and not A.body_text(p).strip()


# ------------------------------------------------------------ OCR và 2 lớp
DOC1 = [*QH, '', 'Số: 123/QĐ-TGPL', '', 'QUYẾT ĐỊNH', 'Về việc phân công người thực hiện trợ giúp pháp lý', '',
        'Căn cứ Luật Trợ giúp pháp lý năm 2017 và các văn bản hướng dẫn thi hành;'] + ['Nội dung điều khoản được trình bày tại dòng này của văn bản.'] * 14 + ['', '- Nơi nhận: như trên']


def test_read_scan(tmp_path):
    src = make(tmp_path / 's.pdf', [DOC1, ['Trang tiếp theo của văn bản'] * 25, [*QH, '', 'Số: 9/TB-TGPL', '', 'THÔNG BÁO'] + ['Nội dung thông báo.'] * 20], scan=True)
    pages = A.read_file(src, 3, 3)
    f = [A.features(p) for p in pages]
    assert [p['how'] for p in pages] == ['ocr'] * 3 and f[0]['so'] == '123/QĐ-TGPL' and f[0]['loai'] == 'QUYẾT ĐỊNH'
    assert f[2]['start'] and f[2]['so'] == '9/TB-TGPL'
    t = time.time()
    assert A.read_file(src, 3, 3) == json.loads(json.dumps(pages)) and time.time() - t < .5  # lần hai lấy từ bộ nhớ đệm


@pytest.mark.parametrize('rot', [0, 90, 180, 270])
def test_searchable(tmp_path, rot):
    from difflib import SequenceMatcher
    src = make(tmp_path / 's.pdf', [DOC1], scan=True, rot=0)
    d = pymupdf.open(src)
    if rot:  # ảnh nằm ngang + /Rotate: vẫn hiển thị đứng
        o = pymupdf.open()
        q = o.new_page(width=842 if rot % 180 else 595, height=595 if rot % 180 else 842)
        q.show_pdf_page(q.rect, d, 0, rotate=rot)
        q.set_cropbox(pymupdf.Rect(5, 10, q.rect.width - 3, q.rect.height - 4))
        q.set_rotation(rot)
        src = str(tmp_path / 'r.pdf')
        o.save(src)
        src2 = pymupdf.open(src)
        assert src2[0].rect.height > src2[0].rect.width
    dst = str(tmp_path / 'o.pdf')
    r = searchable.recognize(src, [0], 'vie', 300)
    searchable.assemble(src, dst, r)
    a, b = pymupdf.open(src)[0], pymupdf.open(dst)[0]
    assert a.get_pixmap(dpi=72).samples == b.get_pixmap(dpi=72).samples  # hình trang không đổi
    want, got = ' '.join(' '.join(DOC1).split()), ' '.join(b.get_text().split())
    assert SequenceMatcher(None, want, got, autojunk=False).ratio() > .97, got
    hit = b.search_for('QUYẾT ĐỊNH')
    assert hit
    word = next(w for w in r[0][1] if w[5].startswith('QUYẾT'))
    k = b.rect.width / r[0][2]
    c = hit[0] * pdf.display_matrix(b)
    assert abs(c.x0 - word[1] * k) < 4 and abs((c.y0 + c.y1) / 2 - (word[2] + word[4] / 2) * k) < 6
    assert searchable.plan(searchable.inspect(dst), {'min_dpi': 150, 'old': 'bad', 'low': 'ocr'}) [0] == 'Chép nguyên'
    dst2 = str(tmp_path / 'o2.pdf')  # OCR lại: thay lớp chữ cũ, không nhân đôi
    searchable.assemble(dst, dst2, r)
    assert abs(len(texts(dst2)[0]) - len(texts(dst)[0])) < 5


def test_visible_text_kept(tmp_path):
    src = make(tmp_path / 's.pdf', [DOC1], scan=True)
    d = pymupdf.open(src)
    d[0].insert_text((400, 800), 'DAU TRANG 7', fontsize=14)
    d.saveIncr()
    dst = str(tmp_path / 'o.pdf')
    assert searchable.assemble(src, dst, searchable.recognize(src, [0], 'vie', 300)) == 1
    assert d[0].get_pixmap(dpi=72).samples == pymupdf.open(dst)[0].get_pixmap(dpi=72).samples


def test_inspect(tmp_path):
    i = searchable.inspect(make(tmp_path / 's.pdf', [DOC1], scan=True, dpi=200))['pages'][0]
    assert i['scan'] and abs(i['dpi'] - 200) <= 2 and i['mau'] == 'Xám' and i['chars'] == 0
    assert searchable.plan({'pages': [i]}, {'min_dpi': 300, 'old': 'bad', 'low': 'skip'})[1:] == ([], 'Chưa đạt')


@pytest.mark.parametrize('rot', [0, 90, 180, 270])
@pytest.mark.parametrize('off', [(0, 0), (40, -25)])
def test_text_position(rot, off):
    """Vẽ lớp chữ thành chữ nhìn thấy để đo đúng chỗ của nó trên trang xoay, CropBox và MediaBox lệch gốc."""
    import numpy as np
    d = pymupdf.open()
    w, h = (842, 595) if rot % 180 else (595, 842)
    p = d.new_page(width=w, height=h)
    p.set_mediabox(pymupdf.Rect(off[0], off[1], off[0] + w, off[1] + h))
    d.xref_set_key(p.xref, 'CropBox', f'[{off[0] + 5} {off[1] + 14} {off[0] + w - 3} {off[1] + h - 30}]')
    p = d.reload_page(p)
    p.set_rotation(rot)
    ff = C.resource('NotoSerif-Regular.ttf')
    searchable.put_text(d, p, [('k', 400, 800, 600, 80, 'HHHHHHHH', 9)], p.rect.width * 4, p.rect.height * 4, pymupdf.Font(fontfile=ff), ff, {})
    x = p.get_contents()[-1]
    d.update_stream(x, d.xref_stream(x).replace(b'3 Tr', b'0 Tr'))
    pm = p.get_pixmap(dpi=288, colorspace=pymupdf.csGRAY)
    ys, xs = np.nonzero(np.frombuffer(pm.samples, np.uint8).reshape(pm.h, pm.stride) < 128)
    assert abs(xs.min() - 400) < 8 and abs(xs.max() - 1000) < 8 and 800 <= ys.min() and ys.max() <= 880


@pytest.mark.skipif(os.name != 'nt', reason='chỉ Windows')
def test_ocr_accented_paths(tmp_path, monkeypatch):
    import tempfile
    from hosopdf.core import ocr
    t = tmp_path / 'Người dùng Đặng'
    (t / 'tessdata').mkdir(parents=True)
    C.copy_file(C.resource('tessdata', 'vie_fast.traineddata'), str(t / 'tessdata/rieng.traineddata'))
    monkeypatch.setattr(tempfile, 'tempdir', str(t))
    monkeypatch.setenv('HOSOPDF_DATA', str(t))
    src = make(tmp_path / 's.pdf', [DOC1], scan=True)
    pm = pymupdf.open(src)[0].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)
    assert 'QUYẾT' in [w[5] for w in ocr.words([pm.tobytes('pnm')], 'rieng')[0]]


# ------------------------------------------------------------ đếm
def test_count(tmp_path):
    mm = lambda a, b: (a * 72 / 25.4, b * 72 / 25.4)
    assert [count.classify(*mm(*s))[0] for s in ((148, 210), (210, 297), (216, 356), (297, 420), (420, 594))] == ['nho', 'a4', 'a4', 'a3', 'lon']
    d = pymupdf.open()
    for s in ((210, 297), (297, 420), (420, 594), (148, 210)):
        d.new_page(width=mm(*s)[0], height=mm(*s)[1])
    p = str(tmp_path / 'a.pdf')
    d.save(p)
    r = count.count_file(p)
    assert (r['n'], r['lon_qd'], count.a4_total(r)) == (4, 4, 8)
    c = count.Cache()
    c.put(p, r)
    assert c.get(p, False) == r and c.get(p, True) is None
    os.utime(p, (1, 1))
    assert c.get(p, False) is None


# ------------------------------------------------------------ file
def test_move_list_and_undo(tmp_path):
    put(tmp_path / 'n', 'P1/H1/HS01.pdf', 'P1/H2/hs02.PDF', 'P1/H2/khac.pdf')
    src, dst = str(tmp_path / 'n'), str(tmp_path / 'd')
    rows = files.plan_list(src, dst, ['HS01', 'hs02.pdf', 'HS09', 'HS01'])
    assert [r['tt'] for r in rows] == ['Sẵn sàng', 'Sẵn sàng', 'KHÔNG TÌM THẤY']
    j = journal.Journal('list')
    ok = [r for r in rows if r['src']]
    assert files.run_list(src, ok, 'move', 'skip', j) == ['Xong'] * 2
    j.close()
    assert tree(dst) == ['P1/H1/HS01.pdf', 'P1/H2/hs02.PDF'] and tree(src) == ['P1/H2/khac.pdf']
    assert journal.undo(j.path) == (2, []) and len(tree(src)) == 3 and tree(dst) == []


def test_undo_after_crash(tmp_path):
    put(tmp_path, 'a.txt', 'b.txt')
    j = journal.Journal('list')
    j.do('move', str(tmp_path / 'a.txt'), str(tmp_path / 'x/a.txt'))
    j._w({'seq': 2, 'state': 'plan', 'op': 'move', 'src': str(tmp_path / 'b.txt'), 'dst': str(tmp_path / 'x/b.txt'), 'new': True})
    j.f.write('{"seq": 3, "sta')
    j.f.close()
    assert journal.listing()[0]['open'] == 1 and journal.undo(j.path) == (1, []) and tree(tmp_path) == ['a.txt', 'b.txt']


def test_undo_copy_guards(tmp_path):
    put(tmp_path, 'a.txt', 'b.txt')
    j = journal.Journal('list')
    for f in 'ab':
        j.do('copy', str(tmp_path / f'{f}.txt'), str(tmp_path / f'o/{f}.txt'))
    j.close()
    (tmp_path / 'o/a.txt').write_text('da sua')
    n, bad = journal.undo(j.path)
    assert n == 1 and bad[0][1] == 'File đã bị sửa' and (tmp_path / 'o/a.txt').exists()


def test_tree(tmp_path):
    put(tmp_path / 'n', 'HD 12 cong ty/a.pdf', 'HD 12 cong ty/con/b.pdf', 'Hợp đồng_7/x.pdf', 'Linh tinh/z.pdf', 'le.pdf', 'Dich2/HD 3/c.pdf')
    src, dst = str(tmp_path / 'n'), str(tmp_path / 'n/Dich')
    cfg = {'whole': True, 'levels': [{'src': 'folder', 'nomatch': 'unknown', 'unknown': 'KHAC', 'rules': [{'keys': 'HD;hop dong', 'folder': 'HOP DONG'}]},
                                     {'src': 'folder', 'nomatch': 'skip', 'unknown': '', 'rules': [{'keys': 'HD *', 'folder': 'So {khop}'}]}]}
    rows, loose = files.plan_tree(src, dst, cfg, dst)
    got = {r['src'].replace(os.sep, '/'): os.path.relpath(r['dst'], dst).replace(os.sep, '/') for r in rows}
    assert loose == 1 and got == {'HD 12 cong ty': 'HOP DONG/So 12/HD 12 cong ty', 'Hợp đồng_7': 'HOP DONG/Hợp đồng_7', 'Linh tinh': 'KHAC/Linh tinh', 'Dich2/HD 3': 'HOP DONG/So 3/HD 3'}
    before = tree(src)
    j = journal.Journal('tree')
    assert set(files.run_tree(src, rows, 'move', 'skip', j)) == {'Xong'}
    j.close()
    assert 'Dich/HOP DONG/So 12/HD 12 cong ty/con/b.pdf' in tree(src) and not os.path.exists(os.path.join(src, 'HD 12 cong ty'))
    n, bad = journal.undo(j.path)
    assert n == 5 and not bad and tree(src) == before


def test_tree_merge_keeps_old(tmp_path):
    put(tmp_path, 'n/HD1/a.txt', 'n/HD1/b.txt', 'd/HD1/a.txt')
    (tmp_path / 'd/HD1/a.txt').write_text('CU')
    j = journal.Journal('tree')
    row = [{'src': 'HD1', 'dst': str(tmp_path / 'd/HD1')}]
    assert files.run_tree(str(tmp_path / 'n'), row, 'move', 'merge', j) == ['Xong, giữ 1 file cũ ở đích']
    assert (tmp_path / 'd/HD1/a.txt').read_text(encoding='utf-8') == 'CU' and tree(tmp_path / 'n') == ['HD1/a.txt']


def test_rename(tmp_path):
    fn = files.compile_rules([('A', 'B'), ('B', 'A'), ('HS cũ', 'HS mới')])
    assert fn('A_B_AB') == ('B_A_AB', 2) and fn('HS cũ 1')[0] == 'HS mới 1'
    put(tmp_path, 'x/A.pdf', 'x/B.pdf', 'x/C.pdf')
    rows = files.plan_rename(str(tmp_path), fn)
    assert [r['tt'] for r in rows] == ['Sẵn sàng', 'Sẵn sàng', 'Không đổi']
    j = journal.Journal('rename')
    assert files.run_rename(str(tmp_path), rows[:2], j) == ['Xong'] * 2
    j.close()
    assert (tmp_path / 'x/A.pdf').read_text(encoding='utf-8') == 'x/B.pdf' and tree(tmp_path) == ['x/A.pdf', 'x/B.pdf', 'x/C.pdf']
    assert journal.undo(j.path)[1] == [] and (tmp_path / 'x/A.pdf').read_text(encoding='utf-8') == 'x/A.pdf'


def test_rename_checks(tmp_path):
    put(tmp_path, 'P1/H1/a.pdf', 'P1/H1/b.pdf', 'P1/H1/c.pdf')
    bad = lambda rules: [r['tt'] for r in files.plan_rename(str(tmp_path), files.compile_rules(rules))]
    assert bad([('a', 'b')])[0] == 'Lỗi: Trùng tên' and bad([('a', 'x:y')])[0].startswith('Lỗi') and bad([('a', '')])[0] == 'Lỗi: Tên rỗng'
    pre = {'levels': [1, 2], 'from': 'root', 'sep': '_', 'join': '.', 'only': False}
    assert files.plan_rename(str(tmp_path), None, pre)[0]['new'] == 'P1.H1_a.pdf'
    pre['levels'], pre['from'] = [1], 'file'
    assert files.plan_rename(str(tmp_path), None, pre)[0]['new'] == 'H1_a.pdf'
    assert files.compile_rules([('hs', 'X')], case=False)('HS 1') == ('X 1', 1)


# ------------------------------------------------------------ các lỗi gặp trên hồ sơ thật
def page_of(no=0, *lines):
    return feat(L(*(lines or ('Nội dung bình thường của trang này',))) + ([{'t': str(no), 'b': [.9, .88, .92, .9]}] if no else []))


def test_faint_handwriting_is_not_blank(tmp_path):
    d = pymupdf.open()
    for k in range(3):
        p = d.new_page()
        if k == 0:  # chữ viết tay nhạt, chỉ chiếm một góc nhỏ
            for i in range(20):
                p.draw_bezier((100 + 9 * i, 300), (103 + 9 * i, 294), (105 + 9 * i, 306), (106 + 9 * i, 299), color=(.55, .55, .6), width=.7)
        if k == 1:  # hạt bụi và vệt gấp giấy
            for i in range(4):
                p.draw_circle((90 + 120 * i, 200 + 90 * i), .5, fill=(0, 0, 0))
            p.draw_line((80, 420), (500, 421), color=(.8, .8, .8))
    d.save(str(tmp_path / 'a.pdf'))
    h = blank.measure(str(tmp_path / 'a.pdf'), 0, 9)
    assert blank.ink(h[0])[0] < blank.DEFAULT['thr']
    assert [blank.is_blank(x, blank.DEFAULT) for x in h] == [False, True, True]


def test_agency_is_not_title():
    top = [{'t': 'CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM', 'b': [.5, .05, .9, .07]}, {'t': 'THÔNG TIN MẪU', 'b': [.2, .09, .4, .1]},
           {'t': 'Số: 12/TTABC-HCTH', 'b': [.18, .12, .42, .13]}]
    f = feat(top + [{'t': 'Kính gửi: Sở ABC', 'b': [.3, .2, .6, .22]}])
    assert (f['title'], f['so'], f['duoi']) == ('CÔNG VĂN', '12/TTABC-HCTH', 'TTABC-HCTH')


def test_missing_number_is_reported():
    f = feat(L(*QH, 'QUYẾT ĐỊNH', 'Về việc phân công'))
    assert 'Không thấy số hiệu' in split.warnings([0], [f], [''], [{'how': 'ocr'}])
    assert split.warnings([0], [feat(L(*QH, 'ĐƠN ĐỀ NGHỊ'))], [''], [{'how': 'ocr'}]) == ''


def test_printed_numbers_keep_pages_together():
    F = [QD, page_of(2, 'Mẫu số 1', 'ĐƠN ĐỀ NGHỊ'), page_of(), page_of(4)]
    assert split.auto(F)[0] == [True, False, False, False]
    assert split.auto([QD, page_of(2), QD, page_of(2)])[0] == [True, False, True, False]


def test_reused_paper():
    draft = feat(L(*QH, 'Số: /GM-SYT', 'GIẤY MỜI'))
    F = [QD]
    for k in range(2, 7):
        F += [draft, page_of(k, *QH, 'Mẫu số 1', 'ĐƠN ĐỀ NGHỊ') if k > 4 else page_of(k)]
    st, fl = split.auto(F + [QD])
    assert [i for i, s in enumerate(st) if s] == [0, 11] and [i for i, x in enumerate(fl) if x == 'matsau'] == [1, 3, 5, 7, 9]
    assert 'mặt sau' in split.warnings(split.segments(st)[0], F + [QD], fl, [{'how': 'ocr'}] * 12)
    # hồ sơ thường gồm nhiều văn bản 2 trang: không được gộp
    assert split.auto([QD, page_of(2)] * 6)[0] == [True, False] * 6


def test_annex_by_heading_and_handwriting():
    assert split.auto([QD, feat(L('PHỤ LỤC II', 'Nhiệm vụ năm 2026'))])[0] == [True, False]
    assert split.auto([QD, feat(L('nội dung kèm số 9 /QĐ-TGPL ngày 5/3/2024 của Trung tâm)'))])[0] == [True, False]
    st, fl = split.auto([QD, feat([])])
    assert st == [True, False] and fl[1] == 'kem'


@pytest.mark.parametrize('k', [1, 2, 3])
def test_sideways_scan(tmp_path, k):
    flat = make(tmp_path / 'f.pdf', [DOC1], scan=True)
    a, _ = A.gray(pymupdf.open(flat)[0], 200)
    a = np.ascontiguousarray(np.rot90(a, k))
    d = pymupdf.open()
    p = d.new_page(width=a.shape[1] * 72 / 200, height=a.shape[0] * 72 / 200)
    p.insert_image(p.rect, stream=ocr.turn(a, 0))
    src, dst = str(tmp_path / 's.pdf'), str(tmp_path / 'o.pdf')
    d.save(src)
    f = A.features(A.read_pages(src, [0])[0])
    assert f['start'] and f['so'] == '123/QĐ-TGPL'
    searchable.assemble(src, dst, searchable.recognize(src, [0], 'vie', 300))
    q = pymupdf.open(dst)[0]
    hit = q.search_for('QUYẾT ĐỊNH')
    assert hit
    w, h = q.rect.width, q.rect.height
    x, y = (hit[0].x0 + hit[0].x1) / 2 / w, (hit[0].y0 + hit[0].y1) / 2 / h
    want = pymupdf.open(flat)[0].rect  # vị trí dòng "QUYẾT ĐỊNH" trên trang thẳng
    u, v = 105 / want.width, (110 + 5 * 22 - 5) / want.height
    ex, ey = {1: (v, 1 - u), 2: (1 - u, 1 - v), 3: (1 - v, u)}[k]
    assert abs(x - ex) < .03 and abs(y - ey) < .03
