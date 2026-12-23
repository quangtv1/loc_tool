"""Xử lý PDF cơ bản: danh sách trang {f: file, p: trang, r: góc xoay thêm}."""
import pymupdf

from .pdf import keep_toc, open_pdf, save_pdf


def build(files, pages, dst):
    """Ghi danh sách trang ra dst. Ghi đè file nguồn được vì nguồn đã đọc vào bộ nhớ."""
    docs = {}
    for f in dict.fromkeys(p['f'] for p in pages):
        with open_pdf(files[f]) as d:
            data = d.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE)
        docs[f] = pymupdf.open(stream=data, filetype='pdf')
    out = pymupdf.open()
    i = 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1]['f'] == pages[i]['f'] and pages[j + 1]['p'] == pages[j]['p'] + 1:
            j += 1
        out.insert_pdf(docs[pages[i]['f']], from_page=pages[i]['p'], to_page=pages[j]['p'])
        i = j + 1
    for k, p in enumerate(pages):
        if p.get('r'):
            out[k].set_rotation((out[k].rotation + p['r']) % 360)
    if len(docs) == 1 and len({p['p'] for p in pages}) == len(pages):
        keep_toc(next(iter(docs.values())), [p['p'] for p in pages], out)
    save_pdf(out, dst, len(pages))


def build_many(files, parts, mode='rename'):
    from .common import resolve
    out = []
    for dst, pages in parts:
        real = resolve(dst, mode)
        if real:
            build(files, pages, real)
            out.append(real)
    return out
