"""Trang trắng: đo mực, chia đoạn, tách và xoá trang trắng."""
import os

import numpy as np
import pymupdf

from .common import clean_name
from .pdf import extract, open_pdf

DEFAULT = {'thr': 0.05, 'delta': 60, 'margin': 8, 'min_run': 1, 'sep_mode': 'drop', 'lone': 'keep'}


STROKES = 12  # từ ngần này nét chữ trở lên thì không phải trang trắng, dù rất ít mực


def strokes(a):
    """Số nét rời cỡ chữ (2–40 mm ở 100 dpi): bắt được chữ viết tay nhạt mà tỉ lệ mực bỏ sót."""
    import cv2
    a = cv2.GaussianBlur(np.ascontiguousarray(a), (3, 3), 0)
    bg = int(np.median(a))
    _, _, st, _ = cv2.connectedComponentsWithStats((a < bg - 30).astype(np.uint8), connectivity=8)
    return sum(7 <= max(w, h) <= 160 and min(w, h) >= 3 and n >= 10 and int(a[y:y + h, x:x + w].min()) < bg - 50
               for x, y, w, h, n in st[1:].tolist())


def measure(path, first, last, margin=8):
    """Biểu đồ độ sáng 256 mức của từng trang [first, last), kèm phần tử thứ 257: số nét chữ (chỉ đo khi ít mực)."""
    doc = open_pdf(path)
    out = []
    for i in range(first, min(last, doc.page_count)):
        try:
            p = doc[i]
            z = 180 / max(p.rect.width, 1)
            pm = p.get_pixmap(matrix=pymupdf.Matrix(z, z), colorspace=pymupdf.csGRAY, alpha=False)
            a = np.frombuffer(pm.samples, np.uint8).reshape(pm.h, pm.stride)[:, :pm.w]
            y, x = int(pm.h * margin / 100), int(pm.w * margin / 100)
            a = a[y:pm.h - y or None, x:pm.w - x or None]
            h, k = np.bincount(a.ravel(), minlength=256).tolist(), 0
            if ink(h)[0] < 1:
                pm = p.get_pixmap(dpi=100, colorspace=pymupdf.csGRAY, alpha=False)
                a = np.frombuffer(pm.samples, np.uint8).reshape(pm.h, pm.stride)[:, :pm.w]
                y, x = int(pm.h * margin / 100), int(pm.w * margin / 100)
                k = strokes(a[y:pm.h - y or None, x:pm.w - x or None])
            out.append(h + [k])
        except Exception:
            out.append(None)  # không đọc được: coi là có nội dung
    doc.close()
    return out


def ink(hist, delta=60):
    """(phần trăm mực, độ sáng nền)"""
    if not hist or not sum(hist):
        return 100.0, 0
    h = np.asarray(hist[:256])
    bg = int(np.searchsorted(np.cumsum(h), h.sum() / 2))
    return float(h[:max(0, bg - delta)].sum() / h.sum() * 100), bg


def is_blank(hist, o):
    v, bg = ink(hist, o['delta'])
    return v < o['thr'] and bg >= 150 and (len(hist) < 257 or hist[256] < STROKES)


def segments(blank, o, forced=None, cuts=()):
    """blank: [bool]; forced: {trang: 's' tách | 'k' giữ}; cuts: trang mở đoạn mới bằng tay. Trả về (đoạn, trạng thái trang)."""
    forced = forced or {}
    n = len(blank)
    st = ['k'] * n
    i = 0
    while i < n:
        j = i
        while j < n and blank[j]:
            j += 1
        for k in range(i, j):
            st[k] = 's' if j - i >= o['min_run'] else 'b'
        i = max(j, i + 1)
    for k, v in forced.items():
        if 0 <= k < n:
            st[k] = v
    segs, cur, wait = [], [], []
    for i in range(n):
        if i in cuts and cur:
            segs.append(cur)
            cur = []
        if st[i] == 's':
            if o['sep_mode'] == 'prev' and (cur or segs):
                (cur or segs[-1]).append(i)
            elif o['sep_mode'] == 'next':
                wait.append(i)
            if cur:
                segs.append(cur)
                cur = []
        elif st[i] == 'b' and o['lone'] == 'drop':
            continue
        else:
            cur += wait + [i]
            wait = []
    if cur:
        segs.append(cur)
    if wait and segs:
        segs[-1] += wait
    return segs, st


def plan(kind, rel, blank, o, dst, keep=()):
    """kind: split | remove. Trả về {'text', 'parts': [(đích, trang)]}."""
    n = len(blank)
    b = [x and i not in keep for i, x in enumerate(blank)]
    d, f = os.path.split(rel)
    stem = os.path.splitext(f)[0]
    if all(b):
        return {'text': 'Bỏ qua (toàn trang trắng)', 'parts': [], 'left': 0}
    if kind == 'remove':
        pages = [i for i in range(n) if not b[i]]
        text = f'Xoá {n - len(pages)} trang' if len(pages) < n else 'Chép nguyên'
        return {'text': text, 'parts': [(os.path.join(dst, d, f), pages)], 'left': len(pages)}
    segs, _ = segments(b, o)
    base = os.path.join(dst, d, clean_name(stem)) if o.get('own_folder', True) else os.path.join(dst, d)
    parts = [(os.path.join(base, f'{clean_name(stem)}_{k:03d}.pdf'), s) for k, s in enumerate(segs, 1)]
    if len(segs) == 1 and len(segs[0]) == n:
        return {'text': 'Chép nguyên', 'parts': parts, 'left': 1}
    return {'text': f'Tách thành {len(segs)} file', 'parts': parts, 'left': len(segs)}


__all__ = ['DEFAULT', 'measure', 'ink', 'is_blank', 'segments', 'plan', 'extract']
