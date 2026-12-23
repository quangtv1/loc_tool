import multiprocessing
import sys


def self_test(out):
    """HoSoPDF.exe --kiem-tra ket_qua.txt : chạy thử OCR, tách và PDF 2 lớp trong bản đóng gói."""
    import os
    import tempfile
    import time
    import traceback
    import pymupdf
    from hosopdf.core import analyze, common, jobs, pdf, searchable
    log = []
    try:
        with tempfile.TemporaryDirectory() as d:
            font, src = common.resource('NotoSerif-Regular.ttf'), os.path.join(d, 'thử.pdf')
            t, o = pymupdf.open(), pymupdf.open()
            for so in ('123/QĐ-TGPL', '45/QĐ-TGPL'):
                p = t.new_page()
                for i, s in enumerate(['CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM', 'Độc lập - Tự do - Hạnh phúc', 'Số: ' + so, 'QUYẾT ĐỊNH'] + ['Nội dung thử của văn bản này.'] * 12):
                    p.insert_text((70, 110 + 26 * i), s, fontfile=font, fontname='F', fontsize=14)
                q = o.new_page()
                q.insert_image(q.rect, stream=p.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY).tobytes('jpeg'))
            o.save(src)
            t0 = time.time()
            pages = analyze.read_file(src, 2, 2)
            f = [analyze.features(p) for p in pages]
            log.append(f'OCR: {[(x["loai"], x["so"], x["start"]) for x in f]} {time.time() - t0:.1f}s {[p.get("err", "") for p in pages]}')
            got = []
            jobs.run(searchable.recognize, [(src, [i], 'vie', 300) for i in (0, 1)], 2, lambda i, r, e: got.extend(r or []) or (e and log.append(e)))
            dst = os.path.join(d, 'ra.pdf')
            searchable.assemble(src, dst, sorted(got, key=lambda x: x[0]))
            n = [len(p.search_for('QUYẾT ĐỊNH')) for p in pymupdf.open(dst)]
            log.append(f'2 lop: tim thay {n}')
            r = pdf.split_file(dst, [(os.path.join(d, f'{i}.pdf'), [i]) for i in (0, 1)])
            log.append(f'Tach: {[e for _, e in r]}')
            ok = [x['so'] for x in f] == ['123/QĐ-TGPL', '45/QĐ-TGPL'] and n == [1, 1] and not any(e for _, e in r)
    except Exception:
        ok = False
        log.append(traceback.format_exc())
    with open(out, 'w', encoding='utf-8') as h:
        h.write('\n'.join(log + ['DAT' if ok else 'KHONG DAT']))
    return 0 if ok else 1


if __name__ == '__main__':
    multiprocessing.freeze_support()
    if len(sys.argv) == 3 and sys.argv[1] == '--kiem-tra':
        sys.exit(self_test(sys.argv[2]))
    from hosopdf.ui.main import main
    sys.exit(main())
