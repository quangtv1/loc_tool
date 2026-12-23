# pyinstaller HoSoPDF.spec
a = Analysis(['run.py'], datas=[], hiddenimports=['psutil'],
             excludes=['onnxruntime', 'pymupdf_layout', 'pymupdf4llm', 'networkx', 'tabulate', 'tkinter', 'pytest', 'yaml', 'sympy', 'PIL', 'PySide6.QtNetwork', 'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtOpenGL'])
drop = ('qt6quick', 'qt6qml', 'qt6pdf', 'qt6virtualkeyboard', 'opengl32sw', 'qt6network', 'opencv_videoio', 'qt6opengl', 'translations')
a.binaries = [b for b in a.binaries if not any(d in b[0].lower() for d in drop)]
a.datas = [d for d in a.datas if not any(k in d[0].lower().replace('\\', '/') for k in ('translations', 'pymupdf/layout'))]
a.binaries = [b for b in a.binaries if 'pymupdf/layout' not in b[0].lower().replace('\\', '/')]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name='HoSoPDF', console=False, icon='resources/ui/app.ico', version='version.txt')
coll = COLLECT(exe, a.binaries, a.datas, Tree('resources', prefix='resources'), name='HoSoPDF')
