"""Nhật ký ghi trước khi làm, để hoàn tác được cả khi ứng dụng tắt giữa chừng."""
import json
import os
import time

from .common import app_dir, clean_name, copy_file, lp, move_file


def folder():
    return app_dir('nhat_ky')


class Journal:
    def __init__(self, tool):
        self.path = os.path.join(folder(), f'{time.strftime("%Y%m%d_%H%M%S")}_{time.time_ns() // 1000 % 10**6:06d}_{clean_name(tool)}.jsonl')
        self.f = open(self.path, 'w', encoding='utf-8')
        self.seq = 0
        self._w({'tool': tool, 'time': time.strftime('%Y-%m-%d %H:%M:%S')})

    def _w(self, o):
        self.f.write(json.dumps(o, ensure_ascii=False) + '\n')
        self.f.flush()
        os.fsync(self.f.fileno())

    def do(self, op, src, dst, replace=False):
        """op: move | copy. Ghi 'plan', làm, ghi 'done'."""
        self.seq += 1
        n, new = self.seq, not os.path.exists(lp(dst)) or os.path.normcase(src) == os.path.normcase(dst)
        self._w({'seq': n, 'state': 'plan', 'op': op, 'src': src, 'dst': dst, 'new': new})
        (move_file(src, dst, replace) if op == 'move' else copy_file(src, dst))
        st = os.stat(lp(dst))
        self._w({'seq': n, 'state': 'done', 'size': st.st_size, 'mtime': st.st_mtime_ns})

    def close(self):
        self.f.close()
        if not self.seq:
            os.remove(self.path)


def load(path):
    head, ops = {}, {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            try:
                o = json.loads(line)
            except ValueError:
                continue  # dòng cuối bị cắt khi mất điện
            if 'seq' not in o:
                head.update(o)
            elif o['state'] == 'plan':
                ops[o['seq']] = o
            else:
                ops[o['seq']].update(o)
    return head, [ops[k] for k in sorted(ops)]


def listing():
    out = []
    for f in sorted(os.listdir(folder()), reverse=True):
        if f.endswith('.jsonl'):
            p = os.path.join(folder(), f)
            head, ops = load(p)
            if ops:
                out.append({'path': p, 'tool': head.get('tool', ''), 'time': head.get('time', ''), 'n': len(ops),
                            'open': sum(o['state'] != 'done' for o in ops), 'undone': head.get('undone', '')})
    return out


def undo(path, progress=None):
    """Hoàn tác theo thứ tự ngược. Trả về (số mục đã trả lại, [(đường dẫn, lý do không trả được)])."""
    _, ops = load(path)
    ok, bad = 0, []
    for k, o in enumerate(reversed(ops)):
        src, dst = o['src'], o['dst']
        try:
            here = os.path.exists(lp(dst))
            if o['op'] == 'move':
                if not here and os.path.exists(lp(src)):
                    continue  # chưa kịp làm
                if not o.get('new', True):
                    bad.append((dst, 'File cũ ở đích đã bị ghi đè'))
                elif not here:
                    bad.append((dst, 'Không còn file'))
                elif os.path.exists(lp(src)) and os.path.normcase(src) != os.path.normcase(dst):
                    bad.append((dst, 'Chỗ cũ đã có file khác'))
                else:
                    move_file(dst, src)
                    _prune(os.path.dirname(dst))
                    ok += 1
            elif here:
                st = os.stat(lp(dst))
                if o['state'] != 'done' or not o.get('new', True):
                    bad.append((dst, 'Không chắc là bản chép của lần này'))
                elif (st.st_size, st.st_mtime_ns) != (o['size'], o['mtime']):
                    bad.append((dst, 'File đã bị sửa'))
                elif not os.path.exists(lp(src)):
                    bad.append((dst, 'File gốc không còn, giữ lại bản chép'))
                else:
                    os.remove(lp(dst))
                    _prune(os.path.dirname(dst))
                    ok += 1
        except OSError as e:
            bad.append((dst, str(e)))
        if progress:
            progress(k + 1, len(ops))
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps({'undone': time.strftime('%Y-%m-%d %H:%M:%S')}) + '\n')
    return ok, bad


def _prune(d):
    """Xoá thư mục vừa rỗng, đi lên dần."""
    for _ in range(12):
        try:
            os.rmdir(lp(d))
        except OSError:
            return
        d = os.path.dirname(d)
