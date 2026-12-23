"""Di chuyển theo danh sách, phân cấp thư mục, đổi tên hàng loạt."""
import csv
import io
import os
import re
import unicodedata
from collections import defaultdict

from .analyze import norm
from .common import bad_name, clean_name, inside, is_junk, lp, natural_key, same_path, scan, unique

KNOWN_EXT = {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.jpg', '.jpeg', '.png', '.tif', '.tiff', '.txt', '.xml', '.zip', '.rar'}


def read_text(path):
    with open(lp(path), 'rb') as f:
        b = f.read()
    for enc in ('utf-8-sig', 'cp1258', 'latin-1'):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass


def read_table(path):
    """Các dòng của .xlsx / .csv / .txt, mỗi dòng là danh sách chữ."""
    if path.lower().endswith('.xlsx'):
        from openpyxl import load_workbook
        wb = load_workbook(lp(path), read_only=True, data_only=True)
        rows = [['' if c is None else str(c) for c in r] for r in wb.worksheets[0].iter_rows(values_only=True)]
        wb.close()
        return rows
    t = read_text(path)
    head = t.splitlines()[0] if t.strip() else ''
    sep = '\t' if '\t' in head else ';' if head.count(';') >= head.count(',') and ';' in head else ','
    return [r for r in csv.reader(io.StringIO(t), delimiter=sep) if r]


# ---------------------------------------------------------------- theo danh sách tên
def key(s):
    return unicodedata.normalize('NFC', s).strip().casefold()


def plan_list(root, dst, names, kind='noext', levels=3, exclude=None, stop=None):
    """kind: noext | ext | contains. Trả về các dòng {ten, src, dst, tt}."""
    files = scan(root, exclude=exclude, stop=stop)
    idx = defaultdict(list)
    for r in files:
        f = os.path.basename(r)
        idx[key(f if kind == 'ext' else os.path.splitext(f)[0])].append(r)
    rows, seen, taken = [], set(), set()
    for name in dict.fromkeys(x.strip() for x in names if x.strip()):
        k = key(name)
        if kind == 'noext' and os.path.splitext(k)[1] in KNOWN_EXT:
            k = os.path.splitext(k)[0]
        hit = [r for r in files if k in key(os.path.basename(r))] if kind == 'contains' else idx.get(k, [])
        if not hit:
            rows.append({'ten': name, 'src': '', 'dst': '', 'tt': 'KHÔNG TÌM THẤY'})
        for r in hit:
            if r in seen:
                rows.append({'ten': name, 'src': r, 'dst': '', 'tt': 'Đã có ở dòng trên'})
                continue
            seen.add(r)
            d = os.path.dirname(r)
            parts = d.split(os.sep) if d else [os.path.basename(os.path.abspath(root))]
            p = os.path.join(dst, *(parts[-levels:] if levels else parts), os.path.basename(r))
            tt = 'Đích đã có' if os.path.exists(lp(p)) else 'Trùng đích' if os.path.normcase(p) in taken else 'Sẵn sàng'
            taken.add(os.path.normcase(p))
            rows.append({'ten': name, 'src': r, 'dst': p, 'tt': tt})
    return rows


def run_list(root, rows, op, mode, journal, progress=None, stop=None):
    """mode khi đích đã có: skip | overwrite | rename. Trả về kết quả từng dòng."""
    out = []
    for k, r in enumerate(rows):
        if stop and stop():
            out.append('Đã dừng – chưa xử lý')
            continue
        try:
            d = r['dst']
            if os.path.exists(lp(d)):
                if mode == 'skip':
                    out.append('Bỏ qua, đích đã có')
                    continue
                d = unique(d) if mode == 'rename' else d
            journal.do(op, os.path.join(root, r['src']), d, replace=mode == 'overwrite')
            out.append('Xong')
        except OSError as e:
            out.append(f'Lỗi: {e.strerror or e}')
        progress and progress(k + 1, len(rows))
    return out


# ---------------------------------------------------------------- phân cấp thư mục
def units(root, exclude=None):
    """(các thư mục hồ sơ = thư mục có chứa file, số file nằm ngay ở gốc). Đã là hồ sơ thì không xét thư mục con."""
    out, loose = [], 0
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted((x for x in dirs if not (exclude and same_path(os.path.join(d, x), exclude))), key=natural_key)
        files = [f for f in files if not is_junk(f)]
        if d == root:
            loose = len(files)
        elif files:
            out.append(os.path.relpath(d, root))
            dirs[:] = []
    return out, loose


def key_regex(k, whole=True):
    """* = chuỗi không có dấu phân cách, # = một chữ số; so không dấu, không phân biệt hoa/thường."""
    s = ''.join('([A-Z0-9]+)' if p == '*' else '[0-9]' if p == '#' else r'[\W_]+'.join(map(re.escape, norm(p).split()))
                if p.strip() else r'[\W_]+' for p in re.split(r'([*#]|\s+)', k.strip()) if p)
    return re.compile(rf'(?<![A-Z0-9]){s}(?![A-Z0-9])' if whole else s)


def plain(s):
    s = unicodedata.normalize('NFD', s.replace('Đ', 'D').replace('đ', 'd'))
    return ''.join(c for c in s if not unicodedata.combining(c)).upper()


def compile_level(lv, whole):
    ks = [(len(re.sub(r'[*#\s]', '', k)), -i, key_regex(k, whole), r['folder']) for i, r in enumerate(lv['rules'])
          for k in r['keys'].split(';') if re.sub(r'[*#\s]', '', k)]
    return sorted(ks, key=lambda x: (-x[0], -x[1]))


def match_level(lv, keys, folder, files):
    texts = ([plain(folder)] if lv['src'] in ('folder', 'both') else []) + \
            ([plain(f) for f in files] if lv['src'] in ('file', 'both') else [])
    for t in texts:
        for _, _, rx, name in keys:
            m = rx.search(t)
            if m:
                g = next((x for x in m.groups() if x), m[0])
                return re.sub(r'\{khop\}', lambda _: g, name, flags=re.I)
    return None


def plan_tree(root, dst, cfg, exclude=None):
    """cfg: {'whole', 'levels': [{'src','nomatch','unknown','rules':[{'keys','folder'}]}]}"""
    us, loose = units(root, exclude)
    comp = [compile_level(lv, cfg.get('whole', True)) for lv in cfg['levels']]
    rows, taken = [], {}
    for u in us:
        names = [f for f in os.listdir(lp(os.path.join(root, u))) if not is_junk(f)]
        parts, err = [], ''
        for n, (lv, ks) in enumerate(zip(cfg['levels'], comp), 1):
            v = match_level(lv, ks, os.path.basename(u), names)
            if v is None:
                if lv['nomatch'] == 'error':
                    err = f'Cấp {n}: không khớp quy tắc'
                v = lv.get('unknown') or 'CHƯA PHÂN LOẠI' if lv['nomatch'] == 'unknown' else ''
            parts.append(v)
        p = os.path.join(dst, *(clean_name(x) for x in parts if x), os.path.basename(u))
        k = os.path.normcase(p)
        tt = f'Lỗi: {err}' if err else 'Trùng đích' if k in taken else 'Đích đã có' if os.path.exists(lp(p)) else 'Sẵn sàng'
        taken[k] = u
        rows.append({'src': u, 'cap': parts, 'dst': '' if err else p, 'tt': tt})
    return rows, loose


def run_tree(root, rows, op, mode, journal, progress=None, stop=None):
    """mode khi đích đã có: skip | merge (file trùng giữ file cũ) | rename. Chuyển từng file để hoàn tác được."""
    out = []
    for k, r in enumerate(rows):
        src, d = os.path.join(root, r['src']), r['dst']
        if stop and stop():
            out.append('Đã dừng – chưa xử lý')
            continue
        try:
            if inside(d, src):
                raise OSError('Đích nằm trong chính hồ sơ này')
            if os.path.exists(lp(d)):
                if mode == 'skip':
                    out.append('Bỏ qua, đích đã có')
                    continue
                d = unique(d) if mode == 'rename' else d
            kept, fs = 0, [os.path.relpath(os.path.join(a, f), lp(src)) for a, _, b in os.walk(lp(src)) for f in b]
            for f in fs:
                if os.path.exists(lp(os.path.join(d, f))):
                    kept += 1
                    continue
                journal.do(op, os.path.join(src, f), os.path.join(d, f))
            if op == 'move':
                for a, _, _ in os.walk(lp(src), topdown=False):
                    try:
                        os.rmdir(a)
                    except OSError:
                        pass
            out.append(f'Xong, giữ {kept} file cũ ở đích' if kept else 'Xong')
        except OSError as e:
            out.append(f'Lỗi: {e.strerror or e}')
        progress and progress(k + 1, len(rows))
    return out


# ---------------------------------------------------------------- đổi tên
def compile_rules(rules, kind='token', case=True):
    """Gộp mọi quy tắc thành một biểu thức, cụm dài trước; quét một lượt nên không đổi dây chuyền."""
    m = {}
    for a, b in rules:
        a = unicodedata.normalize('NFC', a)
        if a:
            m.setdefault(a if case else a.casefold(), b)
    if not m:
        return None
    s = '|'.join(re.escape(a) for a in sorted(m, key=len, reverse=True))
    s = {'token': rf'(?<![^\W_])(?:{s})(?![^\W_])', 'exact': rf'^(?:{s})$'}.get(kind, s)
    rx = re.compile(s, 0 if case else re.I)
    return lambda t: rx.subn(lambda x: m[x[0] if case else x[0].casefold()], unicodedata.normalize('NFC', t))


def plan_rename(root, fn, prefix=None, exts=None, stop=None, exclude=None):
    """prefix: {'levels': [1,2], 'from': 'root'|'file', 'sep': '_', 'join': '_', 'only': bool} hoặc None."""
    rows = []
    for r in scan(root, exts, exclude, stop):
        d, f = os.path.split(r)
        stem, ext = os.path.splitext(f)
        new, hit = fn(stem) if fn else (stem, 0)
        if prefix and (hit or not prefix.get('only')):
            ps = d.split(os.sep) if d else []
            ps = ps[::-1] if prefix['from'] == 'file' else ps
            pre = prefix['join'].join(ps[i - 1] for i in prefix['levels'] if 0 < i <= len(ps))
            if pre and not new.startswith(pre + prefix['sep']):
                new = pre + prefix['sep'] + new
        rows.append({'dir': d, 'old': f, 'new': new + ext, 'tt': ''})
    check_names(root, rows)
    return rows


def check_names(root, rows):
    going = {os.path.normcase(os.path.join(r['dir'], r['old'])) for r in rows if r['new'] != r['old']}
    count = defaultdict(int)
    for r in rows:
        count[key(os.path.join(r['dir'], r['new']))] += 1
    for r in rows:
        k = os.path.join(r['dir'], r['new'])
        if r['new'] == r['old']:
            r['tt'] = 'Không đổi'
        elif bad_name(r['new']) or r['new'] == os.path.splitext(r['old'])[1]:
            r['tt'] = 'Lỗi: ' + (bad_name(r['new']) or 'Tên rỗng')
        elif count[key(k)] > 1:
            r['tt'] = 'Lỗi: Trùng tên'
        elif os.path.exists(lp(os.path.join(root, k))) and os.path.normcase(k) not in going \
                and os.path.normcase(k) != os.path.normcase(os.path.join(r['dir'], r['old'])):
            r['tt'] = 'Lỗi: Đã có file này'
        else:
            r['tt'] = 'Sẵn sàng'


def run_rename(root, rows, journal, dst=None, progress=None, stop=None):
    """dst: thư mục đích khi chọn chép ra chỗ khác; None = đổi tại chỗ (đổi vòng A↔B đi qua tên tạm)."""
    out, later = [''] * len(rows), []
    for k, r in enumerate(rows):
        if stop and stop():
            out[k] = 'Đã dừng – chưa xử lý'
            continue
        a, b = os.path.join(root, r['dir'], r['old']), os.path.join(dst or root, r['dir'], r['new'])
        try:
            if dst:
                if os.path.exists(lp(b)):
                    raise FileExistsError(17, 'Đích đã có file cùng tên')
                journal.do('copy', a, b)
            elif os.path.exists(lp(b)) and not same_path(a, b):
                t = unique(a + '.doi_ten')
                journal.do('move', a, t)
                later.append((k, t, b, a))
                continue
            else:
                journal.do('move', a, b)
            out[k] = 'Xong'
        except OSError as e:
            out[k] = f'Lỗi: {e.strerror or e}'
        progress and progress(k + 1, len(rows))
    for k, t, b, a in later:
        try:
            journal.do('move', t, b)
            out[k] = 'Xong'
        except OSError as e:
            out[k] = f'Lỗi: {e.strerror or e}'
            if not os.path.exists(lp(a)):
                journal.do('move', t, a)
    progress and progress(len(rows), len(rows))
    return out
