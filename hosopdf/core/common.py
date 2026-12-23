"""Quy tắc file dùng chung: đường dẫn dài, ghi an toàn, trùng tên, quét thư mục, Excel."""
import json
import os
import re
import shutil
import sys
import unicodedata
import uuid

from .. import APP

JUNK = {'desktop.ini', 'thumbs.db', '.ds_store'}
RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}


def app_dir(*sub):
    base = os.environ.get('HOSOPDF_DATA') or os.path.join(
        os.environ.get('LOCALAPPDATA') or os.path.expanduser('~/.local/share'), APP)
    d = os.path.join(base, *sub)
    os.makedirs(d, exist_ok=True)
    return d


def resource(*sub):
    base = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, 'resources', *sub)


def lp(path):
    r"""Đường dẫn dùng để mở file; thêm \\?\ khi dài (Windows)."""
    if os.name != 'nt':
        return path
    path = os.path.abspath(path)
    if len(path) < 240 or path.startswith('\\\\?\\'):
        return path
    return '\\\\?\\UNC\\' + path[2:] if path.startswith('\\\\') else '\\\\?\\' + path


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def inside(child, parent):
    c, p = (os.path.normcase(os.path.abspath(x)) for x in (child, parent))
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def is_junk(name):
    return name.lower() in JUNK or name.startswith('~$')


def natural_key(s):
    return [(0, int(x), '') if x.isdigit() else (1, 0, x) for x in re.split(r'(\d+)', s.casefold()) if x]


def scan(root, exts=None, exclude=None, stop=None):
    """Đường dẫn tương đối của mọi file dưới root. exclude: đúng một thư mục (thường là thư mục đích)."""
    out = []
    root = os.path.abspath(root)
    for d, dirs, files in os.walk(lp(root)):
        if stop and stop():
            break
        plain = d[4:] if d.startswith('\\\\?\\') and not d.startswith('\\\\?\\UNC') else d
        dirs[:] = sorted((x for x in dirs if not (exclude and same_path(os.path.join(plain, x), exclude))), key=natural_key)
        for f in sorted(files, key=natural_key):
            if is_junk(f) or (exts and os.path.splitext(f)[1].lower() not in exts):
                continue
            out.append(os.path.relpath(os.path.join(plain, f), root))
    return out


def clean_name(s, default='khong_ten'):
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', unicodedata.normalize('NFC', str(s))).strip().rstrip('. ')
    if s.split('.')[0].upper() in RESERVED:
        s = '_' + s
    return s[:200] or default


def bad_name(s):
    """Lý do tên file không hợp lệ, '' nếu dùng được."""
    if not s.strip():
        return 'Tên rỗng'
    if len(s) > 255:
        return 'Tên quá dài'
    if re.search(r'[\\/:*?"<>|\x00-\x1f]', s):
        return 'Có ký tự cấm'
    if s[-1] in '. ':
        return 'Kết thúc bằng dấu chấm hoặc dấu cách'
    if s.split('.')[0].upper() in RESERVED:
        return 'Tên dành riêng của Windows'
    return ''


def unique(path, taken=()):
    """path, hoặc path_1, path_2… nếu đã có trên đĩa hay trong taken (tập đường dẫn đã normcase)."""
    stem, ext = os.path.splitext(path)
    k, p = 0, path
    while os.path.exists(lp(p)) or os.path.normcase(p) in taken:
        k += 1
        p = f'{stem}_{k}{ext}'
    return p


def resolve(path, mode):
    """mode: skip | overwrite | rename. None = bỏ qua."""
    if not os.path.exists(lp(path)):
        return path
    return {'skip': None, 'overwrite': path}.get(mode, unique(path) if mode == 'rename' else None)


def tmp_beside(dst):
    os.makedirs(lp(os.path.dirname(os.path.abspath(dst))), exist_ok=True)
    return os.path.join(os.path.dirname(os.path.abspath(dst)), f'~{uuid.uuid4().hex[:10]}.tmp')


def copy_file(src, dst):
    """Chép qua file tạm, so dung lượng rồi mới đổi tên."""
    t = tmp_beside(dst)
    try:
        shutil.copy2(lp(src), lp(t))
        if os.path.getsize(lp(t)) != os.path.getsize(lp(src)):
            raise OSError('Dung lượng bản chép không khớp')
        os.replace(lp(t), lp(dst))
    finally:
        if os.path.exists(lp(t)):
            os.remove(lp(t))


def move_file(src, dst, replace=False):
    if os.path.exists(lp(dst)) and not same_path(src, dst) and not replace:
        raise FileExistsError('Đích đã có file cùng tên')
    os.makedirs(lp(os.path.dirname(os.path.abspath(dst))), exist_ok=True)
    try:
        os.replace(lp(src), lp(dst))
    except OSError as e:
        if getattr(e, 'errno', 0) != 18 and getattr(e, 'winerror', 0) != 17:  # khác ổ đĩa
            raise
        copy_file(src, dst)
        os.remove(lp(src))


def write_json(path, data):
    t = tmp_beside(path)
    with open(t, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(t, path)


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def parse_ranges(text, n):
    """'1-3,5,8-' → [0,1,2,4,7,…]. Sai cú pháp hoặc ngoài phạm vi: ValueError."""
    out = []
    for part in re.split(r'[,;\s]+', text.strip()):
        if not part:
            continue
        m = re.fullmatch(r'(\d*)-(\d*)|(\d+)', part)
        if not m or part == '-':
            raise ValueError(f'Không hiểu "{part}"')
        a, b = (int(m[3]),) * 2 if m[3] else (int(m[1] or 1), int(m[2] or n))
        if not (1 <= a <= n and 1 <= b <= n):
            raise ValueError(f'"{part}" ngoài phạm vi 1-{n}')
        out += range(a - 1, b) if a <= b else range(a - 1, b - 2, -1)
    return out


def fmt_ranges(pages):
    out, i = [], 0
    pages = list(pages)
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        out.append(str(pages[i] + 1) if i == j else f'{pages[i] + 1}-{pages[j] + 1}')
        i = j + 1
    return ', '.join(out)


def write_xlsx(path, sheets):
    """sheets: [(tên, tiêu đề cột, các dòng, dùng dòng tổng?)]. Chữ bắt đầu bằng '=' được ghi nguyên văn."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    for name, head, rows, total in sheets:
        ws = wb.create_sheet(name[:31])
        ws.append(head)
        for r in rows:
            ws.append([re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', v) if isinstance(v, str) else v for v in r])
            for c in ws[ws.max_row]:
                if isinstance(c.value, str) and c.value.startswith('='):
                    c.data_type = 's'
        last = ws.max_row
        for c in ws[1]:
            c.font = Font(bold=True)
            c.fill = PatternFill('solid', fgColor='EBEBEB')
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = f'A1:{get_column_letter(len(head))}{max(last, 1)}'
        for i, h in enumerate(head, 1):
            w = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:300] if i <= len(r) and r[i - 1] is not None])
            ws.column_dimensions[get_column_letter(i)].width = min(60, w + 3)
        if total and rows:
            ws.append(['Tổng'] + [f'=SUM({get_column_letter(i)}2:{get_column_letter(i)}{last})'
                                  if all(isinstance(r[i - 1], (int, float)) for r in rows) else None
                                  for i in range(2, len(head) + 1)])
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)
    t = tmp_beside(path)
    wb.save(lp(t))
    os.replace(lp(t), lp(path))
