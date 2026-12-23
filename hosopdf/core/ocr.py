"""Gọi Tesseract, trả về từ kèm vị trí."""
import os
import shutil
import subprocess
import sys
import tempfile

from .. import APP
from .common import app_dir, copy_file, resource

EXE = 'tesseract.exe' if sys.platform == 'win32' else 'tesseract'


def exe():
    for p in (os.environ.get('HOSOPDF_TESSERACT'), resource('tesseract', EXE), shutil.which('tesseract')):
        if p and os.path.isfile(p):
            return p
    raise RuntimeError('Không tìm thấy Tesseract')


def models():
    """{mã: thư mục}. Người dùng thêm mô hình bằng cách chép .traineddata vào thư mục dữ liệu."""
    out = {}
    for d in (resource('tessdata'), app_dir('tessdata')):
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith('.traineddata') and f != 'osd.traineddata':
                    out[f[:-12]] = d
    return out


def ascii_base():
    """Thư mục tạm có đường dẫn không dấu: Tesseract trên Windows lỗi khi đường dẫn có chữ tiếng Việt."""
    t = tempfile.gettempdir()
    if sys.platform != 'win32' or t.isascii():
        return t
    d = os.path.join(os.environ.get('ProgramData', 'C:\\ProgramData'), APP)
    os.makedirs(d, exist_ok=True)
    return d


def model_dir(lang):
    """Thư mục chứa mô hình, chép sang chỗ không dấu một lần nếu cần."""
    d = models().get(lang)
    if not d:
        raise RuntimeError(f'Không có mô hình OCR "{lang}"')
    if sys.platform != 'win32' or d.isascii():
        return d
    src, to = os.path.join(d, lang + '.traineddata'), os.path.join(ascii_base(), APP + '_tessdata')
    dst = os.path.join(to, lang + '.traineddata')
    if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
        copy_file(src, dst)
    return to


def turn(a, k):
    """Ảnh xám (mảng 2 chiều) xoay ngược chiều kim đồng hồ k*90 độ → PNM."""
    import numpy as np
    a = np.ascontiguousarray(np.rot90(a, k))
    return b'P5\n%d %d\n255\n' % (a.shape[1], a.shape[0]) + a.tobytes()


def score(ws):
    """(độ tin cậy trung bình theo số chữ, số chữ). Từ có khung dựng đứng là chữ nằm ngang trang: tính 0 điểm."""
    n = sum(len(w[5]) for w in ws)
    return sum(w[6] * len(w[5]) for w in ws if len(w[5]) < 3 or w[3] > w[4]) / max(1, n), n


def upright(arrays, lang='vie', dpi=300):
    """arrays: [ảnh xám]. Như words(), nhưng trang quét xoay ngang hoặc ngược được xoay lại rồi đọc.
    Trả về [(từ, k)]: k*90 độ là góc đã xoay, vị trí từ tính trên ảnh đã xoay."""
    out = [(w, 0) for w in words([turn(a, 0) for a in arrays], lang, dpi)]
    probe = 'vie_fast' if 'vie_fast' in models() else lang
    for i, (ws, _) in enumerate(out):
        s, n = score(ws)
        if s >= 60 or n < 40:
            continue
        # đọc thử ở nửa độ phân giải là đủ để chọn hướng
        got = [score(w) for w in words([turn(arrays[i][::2, ::2], k) for k in (1, 2, 3)], probe, dpi // 2)]
        k = max((1, 2, 3), key=lambda k: got[k - 1][0] * min(got[k - 1][1], n))
        if got[k - 1][0] >= max(70, s + 20) and got[k - 1][1] >= 40:
            out[i] = words([turn(arrays[i], k)], lang, dpi)[0], k
    return out


def words(images, lang='vie', dpi=300):
    """images: [bytes PNM]. Trả về mỗi ảnh một danh sách (dòng, x, y, w, h, chữ, độ tin cậy) theo pixel."""
    data = model_dir(lang)
    flags = {'creationflags': 0x08000000} if sys.platform == 'win32' else {}
    with tempfile.TemporaryDirectory(prefix='hosopdf_', dir=ascii_base()) as tmp:
        for i, b in enumerate(images):
            with open(os.path.join(tmp, f'{i}.pnm'), 'wb') as f:
                f.write(b)
        with open(os.path.join(tmp, 'ds.txt'), 'w', newline='\n') as f:
            f.write('\n'.join(f'{i}.pnm' for i in range(len(images))) + '\n')
        cmd = [exe(), 'ds.txt', 'stdout', '--tessdata-dir', data, '-l', lang, '--psm', '3', '--dpi', str(dpi),
               '-c', 'tessedit_create_tsv=1', '-c', 'tessedit_create_txt=0']
        r = subprocess.run(cmd, cwd=tmp, env={**os.environ, 'OMP_THREAD_LIMIT': '1'}, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=300 * len(images), **flags)
        if r.returncode:
            raise RuntimeError('Tesseract: ' + r.stderr.decode('utf-8', 'replace').strip()[-200:])
    out = [[] for _ in images]
    page = 0
    for line in r.stdout.decode('utf-8', 'replace').splitlines():
        c = line.split('\t')
        if len(c) < 12 or not c[0].isdigit():
            continue
        if c[0] == '1':
            page = int(c[1])
        elif c[0] == '5' and c[11].strip() and 1 <= page <= len(out):
            x, y, w, h = map(int, c[6:10])
            out[page - 1].append(((c[2], c[3], c[4]), x, y, w, h, c[11].strip(), max(0, round(float(c[10])))))
    return out
