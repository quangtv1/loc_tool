"""Mở, ghi PDF. Mọi hàm dùng PyMuPDF chạy trong tiến trình con (xem jobs)."""
import os

import pymupdf

from .common import lp, tmp_beside

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)


class PdfError(Exception):
    pass


def open_pdf(path):
    try:
        doc = pymupdf.open(lp(path), filetype='pdf')
    except Exception as e:
        raise PdfError('Không mở được PDF (file hỏng hoặc không phải PDF)') from e
    if doc.needs_pass and not doc.authenticate(''):
        doc.close()
        raise PdfError('PDF có mật khẩu')
    if doc.page_count == 0:
        doc.close()
        raise PdfError('PDF không có trang nào')
    return doc


def save_pdf(doc, dst, expect=None, **kw):
    """Ghi file tạm cạnh đích → mở lại, đếm trang → đổi tên."""
    n = doc.page_count if expect is None else expect
    t = tmp_beside(dst)
    try:
        doc.save(lp(t), **{'garbage': 3, 'deflate': True, 'encryption': pymupdf.PDF_ENCRYPT_NONE, **kw})
        chk = pymupdf.open(lp(t), filetype='pdf')
        ok = chk.page_count == n
        chk.close()
        if not ok:
            raise PdfError('File ghi ra thiếu trang')
        os.replace(lp(t), lp(dst))
    finally:
        if os.path.exists(lp(t)):
            os.remove(lp(t))


def display_matrix(page):
    """Toạ độ PyMuPDF (chưa xoay) → toạ độ như đang hiển thị. page.rotation_matrix sai khi CropBox lệch gốc."""
    w, h = page.cropbox.width, page.cropbox.height
    return {90: pymupdf.Matrix(0, 1, -1, 0, h, 0), 180: pymupdf.Matrix(-1, 0, 0, -1, w, h),
            270: pymupdf.Matrix(0, -1, 1, 0, 0, w)}.get(page.rotation, pymupdf.Matrix(1, 1))


def pdf_matrix(page):
    """Toạ độ PyMuPDF (chưa xoay, gốc trên trái của CropBox) → toạ độ PDF."""
    c, m = page.cropbox, page.mediabox
    return pymupdf.Matrix(1, 0, 0, -1, c.x0, m.y1 - c.y0)


def runs(pages):
    """[0,1,2,5] → [(0,2),(5,5)]"""
    out = []
    for p in pages:
        if out and out[-1][1] == p - 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return out


def extract(src_doc, pages, dst):
    out = pymupdf.open()
    for a, b in runs(pages):
        out.insert_pdf(src_doc, from_page=a, to_page=b, final=True)
    keep_toc(src_doc, pages, out)
    save_pdf(out, dst, len(pages))
    out.close()


def keep_toc(src_doc, pages, out):
    toc = src_doc.get_toc()
    if not toc:
        return
    pos = {p: i + 1 for i, p in enumerate(pages)}
    new, lv = [], 0
    for lvl, title, pg in (t[:3] for t in toc):
        if pg - 1 in pos:
            lv = min(lvl, lv + 1)
            new.append([lv, title, pos[pg - 1]])
    if new:
        out.set_toc(new)


def split_file(src, parts, mode='rename'):
    """parts: [(đường dẫn đích, [trang])]. Trả về [(đích thật | None, lỗi)]."""
    from .common import resolve
    doc = open_pdf(src)
    res = []
    for dst, pages in parts:
        try:
            real = resolve(dst, mode)
            if real:
                extract(doc, pages, real)
            res.append((real, '' if real else 'Đã có, bỏ qua'))
        except Exception as e:
            res.append((None, err_text(e)))
    doc.close()
    return res


def err_text(e):
    if isinstance(e, PdfError):
        return str(e)
    if isinstance(e, PermissionError):
        return 'File đang mở ở chương trình khác hoặc không có quyền ghi'
    if getattr(e, 'errno', 0) == 28:
        return 'Ổ đĩa đầy'
    return f'{type(e).__name__}: {e}'[:200]


def info(path):
    doc = open_pdf(path)
    r = {'n': doc.page_count, 'sizes': [(p.rect.width, p.rect.height) for p in doc]}
    doc.close()
    return r


_open = {}


def _cached(path):
    """Giữ tài liệu vừa mở để vẽ nhiều trang nhanh; tự mở lại khi file đổi."""
    st = os.stat(lp(path))
    key = (path, st.st_size, st.st_mtime_ns)
    if key not in _open:
        for d in _open.values():
            d.close()
        _open.clear()
        with open(lp(path), 'rb') as f:  # đọc vào bộ nhớ, không khoá file trên Windows
            doc = pymupdf.open(stream=f.read(), filetype='pdf')
        if doc.needs_pass:
            doc.authenticate('')
        _open[key] = doc
    return _open[key]


def render(path, page, width, rot=0):
    """Ảnh JPEG của một trang rộng `width` px."""
    p = _cached(path)[page]
    w = p.rect.height if rot % 180 else p.rect.width
    m = pymupdf.Matrix(width / w, width / w).prerotate(rot)
    return p.get_pixmap(matrix=m, alpha=False).tobytes('jpeg', jpg_quality=82)
