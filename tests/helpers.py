import pymupdf

from hosopdf.core.common import resource

FONT = resource('NotoSerif-Regular.ttf')
QH = ['CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM', 'Độc lập - Tự do - Hạnh phúc']


def text_page(doc, lines, w=595, h=842, size=13):
    p = doc.new_page(width=w, height=h)
    for i, t in enumerate(lines):
        if t:
            p.insert_text((60, 110 + i * 22), t, fontfile=FONT, fontname='F', fontsize=size)
    return p


def make(path, pages, scan=False, dpi=200, rot=0):
    d = pymupdf.open()
    for ls in pages:
        text_page(d, ls)
    if scan:
        o = pymupdf.open()
        for p in d:
            q = o.new_page(width=p.rect.width, height=p.rect.height)
            q.insert_image(q.rect, stream=p.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY).tobytes('jpeg', jpg_quality=90))
            q.set_rotation(rot)
        d = o
    d.save(str(path))
    return str(path)


def texts(path):
    with pymupdf.open(str(path)) as d:
        return [p.get_text().strip() for p in d]
