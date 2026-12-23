"""Đọc chữ từng trang và nhận diện đầu / cuối văn bản, tên loại, số hiệu, phụ lục."""
import gzip
import hashlib
import json
import os
import re
import unicodedata
from difflib import SequenceMatcher

import numpy as np
import pymupdf

from . import ocr
from .common import app_dir, lp
from .pdf import display_matrix, open_pdf
from .vocab import V

CACHE_VERSION = 2  # tăng khi đổi cách dựng dòng chữ hoặc cách đo ảnh
QUOC_HIEU = 'CONG HOA XA HOI CHU NGHIA VIET NAM'
TIEU_NGU = 'DOC LAP TU DO HANH PHUC'


# ---------------------------------------------------------------- chữ
def norm(s):
    s = unicodedata.normalize('NFD', str(s).replace('Đ', 'D').replace('đ', 'd').replace('Ð', 'D'))
    s = ''.join(c for c in s if not unicodedata.combining(c)).upper()
    return re.sub('[^A-Z0-9]+', ' ', s).strip()


def similar(a, b):
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def fuzzy(pat, text):
    """Mức giống lớn nhất của pat với một đoạn của text (0..1)."""
    if not text:
        return 0.0
    if pat in text:
        return 1.0
    best, n = 0.0, len(pat)
    for i in range(0, max(1, len(text) - n + 1), 2 if len(text) > 400 else 1):
        m = SequenceMatcher(None, pat, text[i:i + n], autojunk=False)
        if m.real_quick_ratio() > best and m.quick_ratio() > best:
            best = max(best, m.ratio())
            if best > 0.97:
                break
    return best


def upper_ratio(s):
    a = [c for c in s if c.isalpha()]
    return sum(c.isupper() for c in a) / len(a) if a else 0.0


def text_ok(t):
    """Lớp chữ có sẵn có dùng được không (không lỗi font, không phải OCR nhầm tiếng Anh)."""
    w = t.split()
    if len(w) >= 12 and sum(len(x) >= 2 for x in w) < 0.5 * len(w):
        return False
    a = [c for c in t if c.isalpha()]
    if len(a) < 40:
        return True
    if sum(ord(c) > 255 for c in a) < 0.015 * len(a):
        return False
    if len(a) < 150:
        return True
    marked = sum(c in 'đĐ' or len(unicodedata.normalize('NFD', c)) > 1 for c in a)
    odd = sum(bool(re.search(r'[^\W\d_]\d|\d[^\W\d_]{2}|[\[\]{}|~^@\\]', x)) for x in w)
    return marked >= 0.08 * len(a) and odd < 0.12 * len(w)


# ---------------------------------------------------------------- chữ ký số
SIG_WHO = re.compile(r'^\s*(?:Ký bởi|Người ký|Được ký bởi|Digitally signed by|Signed by)\b', re.I | re.M)
SIG_WHEN = re.compile(r'^\s*(?:Thời gian ký|Ngày ký|Date|Signing time)\b', re.I | re.M)


def signature_boxes(page):
    try:
        return [w.rect for w in page.widgets() if w.field_type_string == 'Signature' and not w.rect.is_empty]
    except Exception:
        return []


def body_lines(page):
    """Các dòng (chữ, khung) của lớp chữ, không tính phần hiển thị của chữ ký số."""
    boxes, out = signature_boxes(page), []
    for b in page.get_text('dict', flags=pymupdf.TEXTFLAGS_TEXT).get('blocks', []):
        ls = [(''.join(s['text'] for s in l['spans']).replace('\xa0', ' '), pymupdf.Rect(l['bbox'])) for l in b.get('lines', [])]
        t = '\n'.join(x[0] for x in ls)
        if len(ls) <= 8 and SIG_WHO.search(t) and SIG_WHEN.search(t):
            continue
        for s, r in ls:
            if s.strip() and not any((r.tl + r.br) / 2 in q for q in boxes):
                out.append((s, r))
    return out


def body_text(page):
    return '\n'.join(s for s, _ in body_lines(page))


def text_layer(page):
    m, W, H = display_matrix(page), page.rect.width, page.rect.height
    out = []
    for s, r in body_lines(page):
        r = r * m
        out.append({'t': s.rstrip(), 'b': [r.x0 / W, r.y0 / H, r.x1 / W, r.y1 / H]})
    return sorted(out, key=lambda l: (round(l['b'][1], 2), l['b'][0]))


# ---------------------------------------------------------------- số hiệu
DASHES = dict.fromkeys([0x00AD, *range(0x2010, 0x2016), 0x2212], '-')
SO_GAP = re.compile(r'(?<=[A-ZĐƯ0-9])\s*-\s*(?=[A-ZĐƯ][A-ZĐƯ0-9]+(?!\w))')
SO_HEAD = re.compile(r'^[\W_]{0,8}(?:S[ỐốỔổÔôOoóÓ0]\s*[:;.]?|s\w\s*[:;])[^/]{0,14}/')
SO_FULL = re.compile(r'^[\W_]{0,8}(?:bản án\s+)?s[ốỐổỔôÔoOóÓ0]\s*[:;.]?\s*(\d{1,5}\s*/\s*[\w\-/.]{1,40}(?:\s*-\s*[A-ZĐƯ]{2,})*)', re.I)
SO_SURE = 88


def clean_number_line(t):
    t = re.sub('ĐÐ|ÐĐ', 'Đ', t.translate(DASHES)).replace('Ð', 'Đ')
    return SO_GAP.sub('-', t)


def number_conf(ws):
    """Độ tin cậy của phần số trong dòng "Số: 123/…"; None nếu không phải dòng số hiệu."""
    if not SO_HEAD.match(' '.join(w[4] for w in ws)):
        return None
    cs = []
    for w in ws:
        cs.append((w[5], w[4]))
        if '/' in w[4]:
            break
    num = [c for c, t in cs if re.search(r'\d|/', t)] or [0]
    return min(num + [50]) if cs[-1][1].startswith('/') else min(num)


def find_number(lines):
    """(số hiệu, '' | 'doubt' | 'unread')"""
    for l in lines:
        t = l['t'].strip()
        if l['b'][1] > 0.38 or re.match(r'^\W*s\w\s*[^\s:;]', t):
            continue  # "số 11555/UBND ngày…" viết thường: văn bản được nhắc trong nội dung
        m = SO_FULL.match(clean_number_line(t))
        if m:
            return re.sub(r'\s+', '', m[1]).strip('.-/'), 'doubt' if l.get('sc', 100) < SO_SURE else ''
        if SO_HEAD.match(t):
            return '', 'unread'
    return '', ''


# ---------------------------------------------------------------- dòng OCR
def is_recipient(t):
    return norm(t).startswith('NOI NHAN') or t.lstrip()[:1] in ('-', '–', '—', '\xad')


def split_columns(ws, W):
    """Tách "Nơi nhận" (cột trái) khỏi chức danh (cột phải) khi khoảng trống rộng hơn 3 lần cỡ chữ."""
    if is_recipient(' '.join(w[4] for w in ws)):
        h = sorted(w[3] for w in ws)[len(ws) // 2]
        for k in range(1, len(ws)):
            if ws[k][0] - (ws[k - 1][0] + ws[k - 1][2]) > 3 * h and ws[k][0] > 0.35 * W:
                return [ws[:k], ws[k:]]
    return [ws]


def words_to_lines(words, W, H, frac=1.0):
    """frac: phần chiều cao trang mà ảnh chiếm (tính từ mép trên)."""
    groups = {}
    for key, *w in words:
        groups.setdefault(key, []).append(w)
    out = []
    for g in groups.values():
        low = min(w[1] for w in g) / H * frac >= 0.45
        for ws in split_columns(g, W) if low else [g]:
            l = {'t': ' '.join(w[4] for w in ws),
                 'b': [round(min(w[0] for w in ws) / W, 4), round(min(w[1] for w in ws) / H * frac, 4),
                       round(max(w[0] + w[2] for w in ws) / W, 4), round(max(w[1] + w[3] for w in ws) / H * frac, 4)],
                 'c': round(sum(w[5] for w in ws) / len(ws))}
            sc = number_conf(ws)
            if sc is not None:
                l['sc'] = sc
            out.append(l)
    return sorted(out, key=lambda l: l['b'][1])


# ---------------------------------------------------------------- ảnh: mực, con dấu
def gray(page, dpi, clip=None):
    pm = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False, clip=clip)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.h, pm.stride)[:, :pm.w], pm


def measure_ink(a):
    """(vị trí hàng cuối có mực 0..1, tỉ lệ điểm tối)"""
    s = a[::5, ::5] if a.shape[0] > 800 else a[::2, ::2]
    s = s[:, int(s.shape[1] * .06):int(s.shape[1] * .94)]
    dark = s < int(np.median(s)) - 60
    n = len(s)
    rows = np.nonzero(dark.mean(axis=1) > 0.015)[0]
    rows = rows[(rows > 0.03 * n) & (rows < 0.97 * n)]
    return round(float(rows[-1] / n), 3) if len(rows) else 0.0, round(float(dark.mean()), 4)


def find_seal(a, dpi=100):
    """Con dấu tròn 24–46 mm: [x, y, r] chuẩn hoá theo bề rộng / cao trang."""
    import cv2
    mm = dpi / 25.4
    lo, hi = int(12 * mm), int(23 * mm)
    g = cv2.GaussianBlur(np.ascontiguousarray(a), (0, 0), 2)
    c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, 1.5, lo, param1=70, param2=22, minRadius=lo, maxRadius=hi)
    if c is None:
        return None
    H, W = a.shape
    dark = g < int(np.median(g)) - 40
    th = np.linspace(0, 2 * np.pi, 90, endpoint=False)
    cos, sin = np.cos(th), np.sin(th)

    def cover(x, y, r):
        hit = np.zeros(90, bool)
        for d in range(-4, 5):
            xs, ys = np.rint(x + (r + d) * cos).astype(int), np.rint(y + (r + d) * sin).astype(int)
            ok = (xs >= 0) & (xs < W) & (ys >= 0) & (ys < H)
            hit[ok] |= dark[ys[ok], xs[ok]]
        return hit.mean()
    best = None
    for x, y, r in np.asarray(c).reshape(-1, np.asarray(c).shape[-1])[:60, :3]:
        inner = cover(x, y, r)
        outer = cover(x, y, 1.3 * r) if inner >= 0.95 else 1
        if inner >= 0.95 and outer <= 0.6 and (best is None or inner - outer / 2 > best[0]):
            best = (inner - outer / 2, [round(float(x / W), 3), round(float(y / H), 3), round(float(r / W), 3)])
    return best and best[1]


# ---------------------------------------------------------------- đặc trưng trang
LOAI = sorted(((norm(x), x) for x in V['loai']), key=lambda x: -len(x[0]))
KY, DUNG, CO_QUAN = ([norm(x) for x in V[k]] for k in ('ky', 'dung', 'co_quan'))
LOAI_SET = {n for n, _ in LOAI}


def beside_stamp(t):
    """Tên loại nằm cùng dòng với dấu công văn đến ("Ngày: 26/4… QUYẾT ĐỊNH") → phần tên loại, '' nếu không có."""
    ws = re.sub(r'[\W_]+$', '', t).split()
    for k in range(4, 0, -1):
        tail, pre = ' '.join(ws[-k:]), ws[:-k]
        if pre and norm(tail) in LOAI_SET and upper_ratio(tail) == 1 and (
                re.search(r'\d|\.\.|[^\w\s.,]', ' '.join(pre)) or all(len(w) <= 2 for w in pre)):
            return re.sub(r'^\W+', '', tail)
    return ''


ANNEX = re.compile(r'^(?:\W{0,3}\(\s*(?:[Bb]an hành\s+)?[Kk]|\W{0,3}(?:Ban hành\s+k|K))[èeéẻ]m\s+theo\s*(.*)')
ANNEX_OF = [(norm(x), x) for x in ('THÔNG TƯ LIÊN TỊCH', 'QUYẾT ĐỊNH', 'NGHỊ QUYẾT', 'NGHỊ ĐỊNH', 'THÔNG TƯ', 'THÔNG BÁO', 'KẾ HOẠCH',
                                   'CÔNG VĂN', 'TỜ TRÌNH', 'BÁO CÁO', 'CHỈ THỊ', 'HỢP ĐỒNG', 'BIÊN BẢN')]


def starts(nt, words):
    return any(nt == w or nt.startswith(w + ' ') for w in words)


def is_national(nt, k):
    return similar(nt, QUOC_HIEU) > k or similar(nt, TIEU_NGU) > k


def clean_title(t):
    t = re.sub(r'\(.*?(\)|$)', ' ', re.split(r'\s[Ss][ốỐ]\s*:?\s*\d', t)[0])
    ws = re.sub(r'\s+', ' ', t).strip(' .,:;-–_*\'"“”').split()[:14]
    while ws and not re.search(r'\w{2}', ws[-1]):
        ws.pop()
    while ws and not re.search(r'\w{2}', ws[0]):
        ws.pop(0)
    return ' '.join(ws)


def so_tail(lines):
    """Phần chữ của số hiệu ("TTABC-HCTH"), kể cả khi phần số không đọc được."""
    for l in lines:
        t = clean_number_line(l['t'].strip())
        if l['b'][1] < 0.3 and re.match(r'^\W*[Ss][ốỐổỔôÔoOóÓ0]\b', t):
            m = re.search(r'/\s*([A-ZĐƯ][\w\-]*(?:\s*-\s*[A-ZĐƯ][\w\-]*)*)', t)
            if m:
                return re.sub(r'\s+', '', m[1])
    return ''


def page_number(lines):
    """Số trang in ở giữa mép trên hoặc ở mép dưới; 0 nếu không thấy. Không lấy số tờ viết tay ở góc trên phải."""
    for l in lines:
        x, y, t = (l['b'][0] + l['b'][2]) / 2, l['b'][1], l['t'].strip(' .-–—')
        if not (y < 0.1 and 0.42 < x < 0.58 or y > 0.84 and x > 0.4):
            continue
        t = t.translate(str.maketrans('IlJ|OØ', '111100'))
        if re.fullmatch(r'[1-9]\d{0,2}', t):
            return int(t)
    return 0


def find_type(lines):
    """(loại, tiêu đề, y, số dòng phía trên)"""
    top = [l for l in lines if l['b'][1] < 0.45]
    for i, l in enumerate(top):
        t = re.sub(r'^[^\w(]+', '', l['t']).strip()
        nt = norm(t)
        if nt.startswith('BAN AN SO') and len(t) < 70:
            return 'BẢN ÁN', 'BẢN ÁN', l['b'][1], i
        t = beside_stamp(t) or t
        nt = norm(t)
        if not 2 <= len(t) <= 90 or upper_ratio(t) < 0.7 or is_national(nt, 0.75):
            continue
        # cho phép OCR sai một chữ ở tên loại đủ dài
        hit = next((o for n, o in LOAI if nt == n or nt.startswith(n + ' ') or
                    (len(n) >= 8 and similar(nt[:len(n)], n) >= 0.9 and nt[len(n):len(n) + 1] in ('', ' '))), '')
        if not hit:
            continue
        title, y = t, l['b'][3]
        for m in top[i + 1:i + 4]:
            u = m['t'].strip()
            if upper_ratio(u) <= 0.8 or len(u) >= 80 or m['b'][1] - y >= 0.03 or ':' in u or starts(norm(u), DUNG):
                break
            title, y = title + ' ' + u, m['b'][3]
        return hit, clean_title(title), l['b'][1], i
    for l in top:
        t = l['t'].strip()
        nt = norm(t)
        if l['b'][2] < 0.55 and l['b'][0] + l['b'][2] < 0.84:
            continue  # cột trái: tên cơ quan ban hành
        if l['b'][1] <= 0.4 and len(t.split()) >= 4 and len(t) <= 100 and upper_ratio(t) >= 0.75 \
                and not is_national(nt, 0.7) and fuzzy(QUOC_HIEU, nt) < 0.8 and not starts(nt, CO_QUAN) and fuzzy('CONG THONG TIN DIEN TU', nt) < 0.7:
            return '', clean_title(t), 1, 99
    return '', '', 1, 99


def find_annex(lines):
    """Dòng "(Kèm theo Quyết định số …)" ở đầu trang → (loại văn bản chính | '?', đuôi số hiệu)."""
    top = [l['t'].strip() for l in lines if l['b'][1] < 0.35]
    if any(re.match(r'MAU (SO|TP|TT)\b', norm(t)) for t in top):
        return '', ''  # biểu mẫu
    for t in top:
        m = ANNEX.match(t)
        if m:
            rest = norm(m[1])
            loai = next((o for n, o in ANNEX_OF if similar(n, rest[:len(n)]) >= 0.8), '?')
            k = re.search(r'/\s*([A-ZĐƯ][\w\- ]*?\w)(?=\s+ng|\s*[,;)]|$)', clean_number_line(m[1]))
            return loai, k[1].strip() if k else ''
    if any(re.fullmatch(r'(.{1,3} )?PHU LUC( [0-9IVX]{1,4})?', norm(t)) for t in top):
        return '?', ''
    return '', ''


def features(pg):
    lines = pg['lines']
    head = ' '.join(norm(l['t']) for l in lines if l['b'][1] < 0.32)[:700]
    qh = max(fuzzy(QUOC_HIEU, head), fuzzy(TIEU_NGU, head))
    loai, title, y, above = find_type(lines)
    so, so_check = find_number(lines)
    annex, annex_so = find_annex(lines)
    if qh >= 0.8 and not loai and not title and any(re.search(r'\b\w{0,2}INH ?GUI\b', norm(l['t'])) for l in lines if l['b'][1] < 0.5):
        loai = title = 'CÔNG VĂN'
    if qh >= 0.8 and not so and not so_check and loai in V['can_so']:
        so_check = 'none'
    refs = [k[1] for l in lines if l['b'][1] < 0.25
            for k in re.finditer(r'/\s*([A-ZĐƯ][\w\-]{3,})\s+ng', clean_number_line(l['t']))]
    form = any(l['b'][1] < 0.15 and len(l['t']) < 70 and
               any(k in norm(l['t']) for k in ('MAU SO', 'BAN HANH KEM THEO', 'MAU TP', 'MAU TT')) for l in lines)
    ends = set()
    for l in lines:
        if l['b'][1] < 0.45:
            continue
        for t in re.split(r'\s{4,}', l['t'].strip()) if is_recipient(l['t']) else [l['t'].strip()]:
            nt = norm(t)
            if nt.startswith('NOI NHAN'):
                ends.add('noinhan')
            elif 'KY TEN' in nt or 'GHI RO HO TEN' in nt or (
                    len(t) < 70 and upper_ratio(t) > 0.6 and any(f' {k} ' in f' {nt} ' for k in KY)):
                ends.add('ky')
    seal, cs = pg.get('seal'), [(l['c'], len(l['t'])) for l in lines if 'c' in l]
    if seal:
        ends.add('dau')
    conf = round(sum(c * n for c, n in cs) / max(1, sum(n for _, n in cs))) if cs else 100
    chars = sum(len(l['t']) for l in lines)
    ink = pg.get('ink')
    if ink is None:
        ink = max([l['b'][3] for l in lines if len(l['t'].strip()) > 8] or [0])
    dark = pg.get('dark')
    end = 'noinhan' in ends or bool(seal and seal[1] >= 0.58 and conf >= 75) or \
        (0 < ink < 0.65 and chars >= 60 and (dark is None or dark > 0.01) and conf >= 60)
    return {'qh': round(qh, 2), 'start': qh >= 0.8, 'weak': qh < 0.8 and (form or bool(loai and y < 0.3 and above <= 8)),
            'title': title, 'loai': loai, 'so': so, 'so_check': so_check, 'annex': annex, 'annex_so': annex_so,
            'duoi': so_tail(lines), 'nhac': refs, 'tr': page_number(lines), 'form': form,
            'ends': sorted(ends), 'end': end, 'seal': seal, 'conf': conf, 'chars': chars}


# ---------------------------------------------------------------- đọc cả file
def read_pages(path, pages, src='auto', lang='vie', dpi=300, seal=True):
    """Đọc một nhóm trang. src: auto | ocr | text."""
    doc = open_pdf(path)
    out, todo = [], []
    for i in pages:
        p = doc[i]
        lines = text_layer(p)
        txt = '\n'.join(l['t'] for l in lines)
        has_img = bool(p.get_images())
        pg = {'lines': lines, 'how': 'text', 'seal': None, 'ink': None, 'dark': None}
        if has_img or not txt.strip():
            a, _ = gray(p, 100)
            pg['ink'], pg['dark'] = measure_ink(a)
            if seal:
                try:
                    pg['seal'] = find_seal(a)
                except Exception:
                    pass
        frac = 0
        if src == 'ocr' or (src == 'auto' and (len(txt.strip()) < 60 or not text_ok(txt))):
            frac = 1.0
        elif src == 'auto' and has_img and not features(pg)['start']:
            frac = 0.32
        if frac:
            r = p.rect
            b, _ = gray(p, dpi, None if frac == 1 else pymupdf.Rect(r.x0, r.y0, r.x1, r.y0 + r.height * frac))
            todo.append((len(out), b, frac, i))
        out.append(pg)
    if todo:
        try:
            full = [t[1] for t in todo if t[2] == 1]
            part = [ocr.turn(t[1], 0) for t in todo if t[2] < 1]
            full = iter(ocr.upright(full, lang, dpi) if full else [])
            part = iter(ocr.words(part, lang, dpi) if part else [])
            res = [next(full) if t[2] == 1 else (next(part), 0) for t in todo]
        except Exception as e:
            for k, *_ in todo:
                out[k].update(how='loi', err=str(e)[:200])
        else:
            for (k, a, frac, i), (ws, turn) in zip(todo, res):
                h, w = np.rot90(a, turn).shape
                if turn and out[k]['ink'] is not None:
                    g = np.ascontiguousarray(np.rot90(gray(doc[i], 100)[0], turn))
                    out[k]['ink'], out[k]['dark'] = measure_ink(g)
                    out[k]['seal'] = find_seal(g) if seal else None
                new = words_to_lines(ws, w, h, frac)
                if frac < 1:
                    out[k].update(lines=new + [l for l in out[k]['lines'] if l['b'][1] >= 0.31], how='text+ocr')
                else:
                    out[k].update(lines=new, how='ocr')
    doc.close()
    return out


def cache_path(path, *opt):
    st = os.stat(lp(path))
    key = json.dumps([os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns, CACHE_VERSION, *opt])
    return os.path.join(app_dir('ocr_cache'), hashlib.sha1(key.encode()).hexdigest() + '.json.gz')


def cache_load(f):
    try:
        with gzip.open(f, 'rt', encoding='utf-8') as h:
            return json.load(h)
    except (OSError, ValueError, EOFError):
        return None


def cache_save(f, pages, limit=300 << 20):
    d = os.path.dirname(f)
    with gzip.open(f + '.tmp', 'wt', encoding='utf-8') as h:
        json.dump(pages, h, ensure_ascii=False)
    os.replace(f + '.tmp', f)
    fs = sorted((os.path.join(d, x) for x in os.listdir(d)), key=os.path.getmtime, reverse=True)
    total = 0
    for x in fs:
        total += os.path.getsize(x)
        if total > limit and x != f:
            os.remove(x)


def read_file(path, n, workers, src='auto', lang='vie', dpi=300, seal=True, on_page=None, stop=None):
    """Đọc cả file. on_page(i, trang) gọi khi xong từng trang. Trả về danh sách trang (None = chưa đọc vì bị dừng)."""
    from . import jobs
    f = cache_path(path, src, lang, dpi, seal)
    got = cache_load(f)
    if got and len(got) == n:
        for i, p in enumerate(got):
            on_page and on_page(i, p)
        return got
    size = max(1, min(4, n // (workers * 4)))
    groups = [list(range(a, min(n, a + size))) for a in range(0, n, size)]
    out = [None] * n

    def back(k, r, e):
        for j, i in enumerate(groups[k]):
            out[i] = r[j] if r else {'lines': [], 'how': 'loi', 'err': e, 'seal': None, 'ink': None, 'dark': None}
            on_page and on_page(i, out[i])
    jobs.run(read_pages, [(path, g, src, lang, dpi, seal) for g in groups], min(workers, len(groups)), back, stop)
    if all(p and p['how'] != 'loi' for p in out):
        cache_save(f, out)
    return out
