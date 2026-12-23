"""Ghép trang thành văn bản, tách theo quy tắc, đặt tên."""
import os
import re

from .analyze import fuzzy, norm
from .common import clean_name

DEFAULT = {'forms': True, 'after': 'split'}
WARN_SO = {'none': 'Không thấy số hiệu', 'doubt': 'Số hiệu cần kiểm tra', 'unread': 'Không đọc được số hiệu'}
RULE_KIND = {'starts': 'Bắt đầu bằng', 'equals': 'Bằng đúng', 'contains': 'Chứa', 'fuzzy': 'Gần giống', 'pattern': 'Mẫu (* #)'}
RULE_ACT = {'start': 'Mở file mới', 'sep': 'Tờ phân cách (bỏ)', 'end': 'Kết thúc sau trang', 'group': 'Mở khi giá trị đổi'}
SAMPLE_RULES = [{'t': t, 'code': c, 'm': 'starts', 'reg': None}
                for t, c in (('QUYẾT ĐỊNH', 'QD'), ('BIÊN BẢN', 'BB'), ('THÔNG BÁO', 'TB'), ('ĐƠN', 'DON'))]


def _tail(s):
    return re.sub('[^A-Z]', '', norm(str(s or '').split('/')[-1]))


def is_annex(f, doc, prev_end):
    """f là phụ lục của văn bản đang mở (doc = trang đầu của nó)?"""
    if not doc:
        return False
    if f['annex'] and f['annex'] != '?':
        if f['annex'] != (doc['loai'] or 'CÔNG VĂN'):
            return False
        a, b = sorted((_tail(f['annex_so']), _tail(doc['so'] or doc.get('duoi'))), key=len)
        return not (len(a) > 2 and fuzzy(a, b) < 0.5)
    own = _tail(doc.get('duoi') or doc['so'])
    if prev_end and not f['start'] and len(own) > 3 and any(fuzzy(own, _tail(x)) > 0.85 for x in f.get('nhac', ())):
        return True  # đầu trang nhắc đúng số hiệu của văn bản vừa kết thúc
    hang = f['seal'] and f['seal'][1] < 0.2 and not {'noinhan', 'ky'} & set(f['ends'])
    return bool(prev_end and not f['start'] and (hang or f['annex'] == '?') and (not f['weak'] or f['loai'] == 'DANH SÁCH'))


def numbered(feats):
    """Dựa vào số trang in: ({trang nối tiếp văn bản trước}, {mặt sau giấy tận dụng})."""
    tr = [f.get('tr', 0) if f else 0 for f in feats]
    beg = [bool(f and f['start']) for f in feats]
    cont, back = set(), set()
    for j, m in enumerate(tr):
        s = j - m + 1
        if m >= 2 and s >= 0 and beg[s] and not any(
                beg[k] and not (feats[k]['form'] and tr[k] == k - s + 1) for k in range(s + 1, j + 1)):
            cont.update(range(s + 1, j + 1))
    # in một mặt trên giấy đã dùng: số trang tăng 1 sau mỗi 2 trang quét, điều không thể có ở hồ sơ thường
    i, n = 0, len(feats)
    while i < n:
        if tr[i] < 2:
            i += 1
            continue
        chain = [i]
        for j in range(i + 1, n):
            d, gap = tr[j] - tr[chain[-1]], j - chain[-1]
            if tr[j] and d > 0 and d <= gap <= 2 * d:
                chain.append(j)
            elif gap > 24:
                break
        pairs = list(zip(chain, chain[1:]))
        if sum(tr[b] - tr[a] == 1 and b - a == 2 for a, b in pairs) >= 3:
            s = i - 2 * (tr[i] - 1)
            if s >= 0 and beg[s]:
                pairs.insert(0, (s, i))
            for a, b in pairs:
                cont.update(range(a + 1, b + 1))
                if b - a == 2 * ((tr[b] - tr[a]) if a != s else tr[b] - 1):
                    back.update(range(a + 1, b, 2))
            i = chain[-1] + 1
        else:
            i += 1
    return cont, back


def auto(feats, o=DEFAULT, manual=None):
    """feats: đặc trưng từng trang (None = chưa đọc). manual: {trang: True đầu văn bản | False không phải}.
    Trả về ([đầu?], [cờ]) với cờ: '' weak sau phuluc kem matsau."""
    n, manual = len(feats), manual or {}
    st, flag = [False] * n, [''] * n
    doc, prev_end, after = None, False, False
    cont, back = numbered(feats)
    for i, f in enumerate(feats):
        if f is None:
            st[i] = manual.get(i, i == 0)
            prev_end = False
            continue
        if i in cont:
            after = False
            flag[i] = 'matsau' if i in back else ''
        elif i and is_annex(f, doc, prev_end):
            flag[i], after = 'phuluc', False
        elif i == 0 or f['start']:
            st[i], after = True, False
        elif o['forms'] and f['weak']:
            st[i], flag[i], after = True, 'weak', False
        elif prev_end and f['chars'] < 30:
            flag[i] = 'kem'  # ảnh hoặc chữ viết tay: không đủ chữ để coi là văn bản mới
        elif prev_end and o['after'] == 'split':
            st[i], flag[i], after = True, 'sau', False
        elif after:
            flag[i] = 'kem'
        if i in manual and st[i] != manual[i]:
            st[i], flag[i] = manual[i], ''
        if st[i] or doc is None:
            doc = f
        prev_end = f['end']
        after = after or prev_end
    if n:
        st[0] = True
    return st, flag


def segments(starts, drop=()):
    out, cur = [], None
    for i, s in enumerate(starts):
        if i in drop:
            cur = None
            continue
        if s or cur is None:
            cur = []
            out.append(cur)
        cur.append(i)
    return out


# ---------------------------------------------------------------- quy tắc
def rule_match(rule, lines):
    """(dòng khớp, giá trị) hoặc None."""
    pat, kind = norm(rule['t']), rule['m']
    if kind == 'pattern':
        raw = re.escape(rule['t'].strip()).replace(r'\*', r'(\S+?)').replace(r'\#', r'\d').replace('\\ ', r'\s*')
        rx = re.compile(raw + r'(?!\w)', re.I)
    elif not pat:
        return None
    for l in lines:
        if rule.get('reg'):
            x0, y0, x1, y1 = rule['reg']
            cx, cy = (l['b'][0] + l['b'][2]) / 2, (l['b'][1] + l['b'][3]) / 2
            if not (x0 <= cx <= x1 and y0 <= cy <= y1):
                continue
        if kind == 'pattern':
            m = rx.search(l['t'])
            if m:
                return l, m[0].strip()
            continue
        nt = norm(l['t'])
        if (kind == 'starts' and (nt == pat or nt.startswith(pat + ' '))) or (kind == 'equals' and nt == pat) or \
                (kind == 'contains' and pat in nt) or (kind == 'fuzzy' and fuzzy(pat, nt) >= 0.8):
            return l, l['t'].strip()
    return None


def by_rules(pages, rules, act='start', manual=None):
    """Trả về ([đầu?], {trang phân cách}, [{'code','val','line'} | None])."""
    n, manual = len(pages), manual or {}
    st, drop, info = [False] * n, set(), [None] * n
    last, close = None, False
    for i, p in enumerate(pages):
        hit = None
        for r in rules if p else ():
            m = rule_match(r, p['lines'])
            if m:
                hit = {'code': r['code'], 'val': m[1], 'line': m[0]}
                break
        info[i] = hit
        st[i], close = close, False
        if hit:
            if act == 'start':
                st[i] = True
            elif act == 'sep':
                drop.add(i)
            elif act == 'end':
                close = True
            elif act == 'group' and norm(hit['val']) != last:
                st[i], last = True, norm(hit['val'])
        if i in manual:
            st[i] = manual[i]
            drop.discard(i)
    if n:
        st[0] = True
    return st, drop, info


# ---------------------------------------------------------------- tên file
NAME_DEFAULT = {'struct': '{ten_goc}_{stt}', 'rule': '{ten_goc}_{stt}_{ma}', 'auto': '{stt}_{ten_vb}_{so}'}
NAME_VARS = ['{stt}', '{ten_goc}', '{ma_hs}', '{ten_vb}', '{loai}', '{so}', '{ma}', '{gia_tri}', '{tu_trang}', '{den_trang}']


def make_names(tpl, src, segs, feats, info=None, hold_doubt=True):
    """hold_doubt: không đưa số hiệu còn nghi ngờ vào tên file."""
    stem = os.path.splitext(os.path.basename(src))[0]
    out, used = [], set()
    for k, seg in enumerate(segs):
        f, m = feats[seg[0]] or {}, (info[seg[0]] if info else None) or {}
        code = re.sub(r'^\d+\.\s*', '', stem)
        code = code.rsplit('_', 1)[0] if '_' in code else code
        so = '' if hold_doubt and f.get('so_check') else f.get('so', '')
        v = {'stt': f'{k + 1:02d}', 'ten_goc': stem, 'ma_hs': code, 'so': so.replace('/', '-'),
             'ten_vb': norm(f.get('title') or f.get('loai', '')).replace(' ', '')[:40],
             'loai': norm(f.get('loai', '')).replace(' ', ''), 'ma': m.get('code', ''), 'gia_tri': m.get('val', '')[:40],
             'tu_trang': str(seg[0] + 1), 'den_trang': str(seg[-1] + 1)}
        s = re.sub(r'\{(\w+)\}', lambda x: v.get(x[1], x[0]), tpl)
        s = clean_name(re.sub(r'([_\-. ])[_\-. ]*\1', r'\1', s).strip('_-. '), f'{k + 1:02d}')
        base, j = s, 1
        while s.casefold() in used:
            j += 1
            s = f'{base}_{j}'
        used.add(s.casefold())
        out.append(s)
    return out


def warnings(seg, feats, flag, pages):
    f, w = feats[seg[0]], []
    if f and WARN_SO.get(f['so_check']):
        w.append(WARN_SO[f['so_check']])
    if flag[seg[0]] == 'weak':
        w.append('Điểm tách cần xem lại')
    k = [i for i in seg if flag[i] == 'kem']
    if k:
        w.append(f'Trang {k[0] + 1} có thể là tài liệu khác')
    b = [str(i + 1) for i in seg if flag[i] == 'matsau']
    if b:
        w.append(f'Trang {", ".join(b[:4])}{"…" if len(b) > 4 else ""} có thể là mặt sau giấy tận dụng')
    if any(pages[i] and pages[i]['how'] == 'loi' for i in seg):
        w.append('Lỗi OCR')
    return '; '.join(w)
