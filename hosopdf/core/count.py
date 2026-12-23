"""Đếm trang, phân loại khổ giấy, DPI. Kết quả lưu SQLite để lần sau khỏi đếm lại."""
import json
import os
import sqlite3
import time

from .common import app_dir, lp
from .pdf import open_pdf

A4 = 210 * 297
CLOUD = 0x400000 | 0x1000  # Windows: nội dung chỉ có trên OneDrive


def classify(w_pt, h_pt):
    """(khổ, tỉ lệ so với A4)"""
    k = w_pt * h_pt * (25.4 / 72) ** 2 / A4
    return ('nho' if k < 0.72 else 'a4' if k <= 1.42 else 'a3' if k <= 2.83 else 'lon'), k


def cloud_only(path):
    return bool(getattr(os.stat(lp(path)), 'st_file_attributes', 0) & CLOUD)


def count_file(path, dpi=False):
    from .searchable import page_info
    r = {'n': 0, 'nho': 0, 'a4': 0, 'a3': 0, 'lon': 0, 'lon_qd': 0, 'scan': 0, 'dpi_min': 0, 'dpi_max': 0, 'has_dpi': dpi}
    doc = open_pdf(path)
    r['n'] = doc.page_count
    ds = []
    for p in doc:
        c, k = classify(p.rect.width, p.rect.height)
        r[c] += 1
        if c == 'lon':
            r['lon_qd'] += max(3, round(k))
        if dpi:
            i = page_info(doc, p)
            if i['scan']:
                ds.append(i['dpi'])
    doc.close()
    if ds:
        r.update(scan=len(ds), dpi_min=min(ds), dpi_max=max(ds))
    return r


def a4_total(r, a3=2):
    return r['nho'] + r['a4'] + r['a3'] * a3 + r['lon_qd']


class Cache:
    def __init__(self):
        self.db = sqlite3.connect(os.path.join(app_dir(), 'lich_su_dem.db'))
        self.db.execute('CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, size INT, mtime REAL, data TEXT, counted_at REAL)')

    def get(self, path, dpi):
        st = os.stat(lp(path))
        x = self.db.execute('SELECT size, mtime, data FROM files WHERE path=?', (os.path.normcase(path),)).fetchone()
        if x and x[0] == st.st_size and abs(x[1] - st.st_mtime) <= 2:
            r = json.loads(x[2])
            if r.get('has_dpi') or not dpi:
                return r

    def put(self, path, r):
        st = os.stat(lp(path))
        self.db.execute('INSERT OR REPLACE INTO files VALUES(?,?,?,?,?)',
                        (os.path.normcase(path), st.st_size, st.st_mtime, json.dumps(r), time.time()))

    def close(self):
        self.db.commit()
        self.db.close()
