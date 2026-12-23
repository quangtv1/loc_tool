"""PDF 2 lớp: kiểm tra DPI, OCR, ghi lớp chữ ẩn dưới dạng chữ thật."""
import os
import unicodedata

import numpy as np
import pymupdf

from . import ocr
from .analyze import body_text, signature_boxes, text_ok
from .common import copy_file, lp, resource
from .pdf import display_matrix, open_pdf, pdf_matrix, save_pdf

COLOR = {1: 'Xám', 3: 'Màu', 4: 'Màu'}


def page_info(doc, page):
    """{'scan', 'dpi', 'mau', 'chars', 'bad', 'signed'}"""
    area, best = abs(page.rect), None
    for im in page.get_image_info(xrefs=False):
        r = pymupdf.Rect(im['bbox']) & page.rect
        if not r.is_empty and (best is None or abs(r) > best[0]):
            best = (abs(r), im)
    txt = body_text(page)
    chars = sum(c.isalnum() for c in txt)
    out = {'scan': False, 'dpi': 0, 'mau': '', 'chars': chars, 'bad': chars >= 15 and not text_ok(txt),
           'signed': bool(signature_boxes(page))}
    if best and best[0] >= 0.5 * area:
        im = best[1]
        a, b, c, d = im['transform'][:4]
        w, h = max(1, (a * a + b * b) ** .5) / 72, max(1, (c * c + d * d) ** .5) / 72
        out.update(scan=True, dpi=round(min(im['width'] / w, im['height'] / h)),
                   mau='Đen trắng' if im['bpc'] == 1 and im['colorspace'] <= 1 else COLOR.get(im['colorspace'], 'Khác'))
    return out


def inspect(path):
    doc = open_pdf(path)
    r = {'pages': [page_info(doc, p) for p in doc], 'signed': bool(doc.get_sigflags() > 0)}
    r['signed'] = r['signed'] or any(p['signed'] for p in r['pages'])
    doc.close()
    return r


def plan(inf, o):
    """o: min_dpi, old (bad|all|keep), low (ocr|skip). Trả về (việc, [trang cần OCR], đánh giá)."""
    ps = inf['pages']
    scan = [p for p in ps if p['scan']]
    grade = 'Không có trang scan' if not scan else 'Chưa đạt' if any(p['dpi'] < o['min_dpi'] for p in scan) else 'Đạt'
    todo = [i for i, p in enumerate(ps) if p['scan'] and (p['chars'] < 15 or o['old'] == 'all' or (o['old'] == 'bad' and p['bad']))]
    if grade == 'Chưa đạt' and o['low'] == 'skip':
        return 'Bỏ qua (dưới ngưỡng DPI)', [], grade
    return (f'OCR {len(todo)} trang' if todo else 'Chép nguyên'), todo, grade


def _shot(page):
    pm = page.get_pixmap(dpi=40, colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pm.samples, np.uint8).astype(int)


def drop_text(doc, page):
    """Xoá lớp chữ cũ, giữ ảnh. False (và giữ nguyên trang) nếu việc đó làm đổi hình trang, tức là chữ đang nhìn thấy."""
    if not page.get_text('text').strip():
        return True
    if any(s['type'] != 3 and s.get('opacity', 1) > 0 for s in page.get_texttrace()):
        test = pymupdf.open()
        test.insert_pdf(doc, from_page=page.number, to_page=page.number)
        t = test[0]
        before = _shot(t)
        _redact(t)
        same = np.abs(before - _shot(t)).max() < 40
        test.close()
        if not same:
            return False
    _redact(page)
    return True


def _redact(page):
    links = page.get_links()
    page.add_redact_annot(pymupdf.Rect(0, 0, page.cropbox.width, page.cropbox.height), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    left = {tuple(l['from']) for l in page.get_links()}
    for l in links:
        if tuple(l['from']) not in left:
            page.insert_link(l)


def put_text(doc, page, words, W, H, font, ffile, used, turn=0):
    """Ghi các từ (pixel trên ảnh W×H của trang như đang hiển thị, đã xoay ngược chiều kim đồng hồ turn*90 độ) thành chữ ẩn, từng dòng, có dấu cách thật."""
    lines = {}
    for key, x, y, w, h, t, _ in words:
        lines.setdefault(key, []).append((x, y, w, h, t))
    if not lines:
        return
    page.wrap_contents()
    name = 'HsFont'
    glyphs = used.setdefault(page.insert_font(fontname=name, fontfile=ffile), {})
    # pixel → điểm hiển thị → trang chưa xoay → toạ độ PDF
    back = [(1, 0, 0, 1, 0, 0), (0, 1, -1, 0, W, 0), (-1, 0, 0, -1, W, H), (0, -1, 1, 0, 0, H)][turn]
    to_pdf = pymupdf.Matrix(*back) * pymupdf.Matrix(page.rect.width / W, page.rect.height / H) * ~display_matrix(page) * pdf_matrix(page)
    out = ['BT 3 Tr']
    for ws in lines.values():
        hs = sorted(w[3] for w in ws)
        size = max(4, hs[len(hs) // 2] * 0.95)
        base = sorted(w[1] + w[3] for w in ws)[len(ws) // 2] - size * 0.2
        run = []
        for i, w in enumerate(ws):
            end = ws[i + 1][0] if i + 1 < len(ws) and 0 < ws[i + 1][0] - (w[0] + w[2]) <= 1.2 * size else None
            run.append((w[4], w[0], w[2]))
            if end is not None:
                run.append((' ', w[0] + w[2], end - w[0] - w[2]))
        for t, x, w in run:
            gs = [(font.has_glyph(ord(c)) or font.has_glyph(63), c) for c in unicodedata.normalize('NFC', t)]
            glyphs.update(gs)
            gl = ''.join('%04x' % g for g, _ in gs)
            m = pymupdf.Matrix(w / max(0.01, font.text_length(t, 1)), 0, 0, -size, x, base) * to_pdf
            out.append(f'/{name} 1 Tf {m.a:.4f} {m.b:.4f} {m.c:.4f} {m.d:.4f} {m.e:.3f} {m.f:.3f} Tm <{gl}> Tj')
    out.append('ET')
    xref = doc.get_new_xref()
    doc.update_object(xref, '<<>>')
    doc.update_stream(xref, '\n'.join(out).encode())
    old = page.get_contents()
    doc.xref_set_key(page.xref, 'Contents', '[' + ' '.join(f'{x} 0 R' for x in [*old, xref]) + ']')


def set_unicode(doc, xref, glyphs):
    """Bảng glyph → chữ của riêng mình: bảng mặc định đổi dấu cách thành U+00A0 và '-' thành U+00AD, làm hỏng tìm kiếm."""
    rows = [f'<{g:04x}> <{c.encode("utf-16-be").hex()}>' for g, c in sorted(glyphs.items())]
    cmap = ('/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /HoSo def /CMapType 2 def\n'
            '1 begincodespacerange <0000> <ffff> endcodespacerange\n')
    for i in range(0, len(rows), 100):
        part = rows[i:i + 100]
        cmap += f'{len(part)} beginbfchar\n' + '\n'.join(part) + '\nendbfchar\n'
    new = doc.get_new_xref()
    doc.update_object(new, '<<>>')
    doc.update_stream(new, (cmap + 'endcmap CMapName currentdict /CMap defineresource pop end end').encode())
    doc.xref_set_key(xref, 'ToUnicode', f'{new} 0 R')


def recognize(path, pages, lang, dpi):
    """OCR một nhóm trang → [(số trang, từ, W, H, góc xoay)]"""
    doc = open_pdf(path)
    pms = [doc[i].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False) for i in pages]
    doc.close()
    res = ocr.upright([np.frombuffer(p.samples, np.uint8).reshape(p.h, p.stride)[:, :p.w] for p in pms], lang, dpi)
    return [(i, ws, p.w, p.h, k) for i, p, (ws, k) in zip(pages, pms, res)]


def assemble(src, dst, results):
    """Ghép lớp chữ vào bản sao của src. Trả về số trang phải giữ thêm chữ cũ."""
    if not results:
        copy_file(src, dst)
        return 0
    doc = open_pdf(src)
    ffile = resource('NotoSerif-Regular.ttf')
    font = pymupdf.Font(fontfile=ffile)
    kept, used = 0, {}
    for i, ws, W, H, turn in results:
        page = doc[i]
        kept += not drop_text(doc, page)
        put_text(doc, doc[i], ws, W, H, font, ffile, used, turn)
    try:
        doc.subset_fonts()
    except Exception:
        pass
    for xref, glyphs in used.items():
        set_unicode(doc, xref, glyphs)
    save_pdf(doc, dst)
    doc.close()
    return kept


def exists(p):
    return os.path.exists(lp(p))
