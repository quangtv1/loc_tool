"""Chạy việc nặng ở tiến trình con. Một file làm chết tiến trình không làm hỏng cả lô."""
import multiprocessing as mp
import os
import sys
import threading
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool

CTX = mp.get_context('spawn')


class Stopped(Exception):
    pass


def cpu():
    return os.cpu_count() or 2


def _init(low):
    if low:
        try:
            import psutil
            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == 'win32' else 10)
        except Exception:
            pass


def make_pool(n, low=False):
    return ProcessPoolExecutor(max_workers=max(1, n), mp_context=CTX, initializer=_init, initargs=(low,))


def kill_pool(pool):
    import psutil
    for p in list((getattr(pool, '_processes', None) or {}).values()):
        try:
            me = psutil.Process(p.pid)
            for c in me.children(recursive=True) + [me]:
                c.kill()
        except psutil.Error:
            pass
    pool.shutdown(wait=False, cancel_futures=True)


def run(func, tasks, workers=1, on_result=None, stop=None, low=False):
    """Chạy func(*task) cho từng task. on_result(i, kết quả, lỗi) gọi ở luồng hiện tại, theo thứ tự xong.
    Trả về số task đã xử lý; khi stop() đúng thì dừng ngay, các task còn lại không được gọi on_result."""
    todo = deque(enumerate(tasks))
    alone = deque()  # các task đang chạy lúc một tiến trình chết: chạy lại từng cái để tìm ra file gây lỗi
    done = 0
    on_result = on_result or (lambda *a: None)
    pool, live = None, {}
    try:
        while todo or alone or live:
            if stop and stop():
                return done
            if pool is None:
                pool = make_pool(workers, low)
            q, cap = (alone, 1) if alone else (todo, workers + 1)
            if q is todo or not live:
                while q and len(live) < cap:
                    i, t = q.popleft()
                    live[pool.submit(func, *t)] = (i, t, q is alone)
                    if cap == 1:
                        break
            fin, _ = wait(live, timeout=0.15, return_when=FIRST_COMPLETED)
            broken = []
            for f in fin:
                i, t, single = live.pop(f)
                try:
                    r, e = f.result(), None
                except BrokenProcessPool:
                    if single:
                        r, e = None, 'File làm trình đọc PDF dừng đột ngột'
                        pool = None
                    else:
                        broken.append((i, t))
                        continue
                except Exception as ex:
                    from .pdf import err_text
                    r, e = None, err_text(ex)
                done += 1
                on_result(i, r, e)
            if broken:
                alone.extend(sorted(broken + [v[:2] for v in live.values()]))
                live.clear()
                pool = None
        return done
    finally:
        if pool is not None:
            kill_pool(pool) if live else pool.shutdown(wait=False)


class Service:
    """Một tiến trình thường trực cho việc nhỏ của giao diện (ảnh trang, thông tin file)."""

    def __init__(self, n=2):
        self.n, self.pool, self.lock = n, None, threading.Lock()

    def submit(self, func, *a):
        with self.lock:
            for _ in range(2):
                try:
                    if self.pool is None:
                        self.pool = make_pool(self.n)
                    return self.pool.submit(func, *a)
                except (BrokenProcessPool, RuntimeError):
                    self.pool = None
            raise RuntimeError('Không mở được tiến trình xử lý')

    def call(self, func, *a):
        return self.submit(func, *a).result()

    def close(self):
        if self.pool:
            kill_pool(self.pool)
            self.pool = None
