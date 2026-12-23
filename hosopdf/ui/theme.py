"""Màu, icon và kiểu Cổ điển."""
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..core.common import resource

BG, LINE, LINE2, TEXT, SUB = '#f0f0f0', '#adadad', '#d4d4d4', '#1a1a1a', '#606060'
GREEN, BLUE, HEAD, TAB, SEL, ALT = '#008000', '#2f7bd9', '#ebebeb', '#f7f7f7', '#dcebfa', '#f6f6f6'
ORANGE, RED = '#b45f06', '#c00000'

QSS = f'''
* {{ color:{TEXT}; }}
QMainWindow, QDialog, QWidget#page {{ background:{BG}; }}
QMenuBar {{ background:#f3f4f6; border-bottom:1px solid #dfe2e6; padding:2px 6px; }}
QMenuBar::item {{ padding:5px 12px; background:transparent; }}
QMenuBar::item:selected {{ background:#e5e7eb; }}
QMenu {{ background:white; border:1px solid #d5d8dc; padding:4px 0; }}
QMenu::item {{ padding:6px 26px 6px 14px; }}
QMenu::item:selected {{ background:#eef3fb; }}
QMenu::separator {{ height:1px; background:#eceef1; margin:4px 0; }}
QPushButton, QToolButton {{ background:#e6e6e6; border:1px solid {LINE}; border-radius:3px; padding:4px 14px; min-height:18px; }}
QToolButton {{ padding:4px 8px; }}
QPushButton:hover, QToolButton:hover {{ background:#dcebfa; border-color:{BLUE}; }}
QPushButton:pressed, QToolButton:checked {{ background:#c9dff7; border-color:{BLUE}; }}
QPushButton:disabled, QToolButton:disabled {{ color:#a0a0a0; background:#efefef; border-color:{LINE2}; }}
QPushButton#main {{ background:{GREEN}; color:white; border-color:#006400; padding:4px 22px; }}
QPushButton#main:hover {{ background:#0a900a; }}
QPushButton#main:disabled {{ background:#a9c9a9; border-color:#a9c9a9; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{ background:white; border:1px solid {LINE}; border-radius:2px; padding:0 6px; min-height:24px; selection-background-color:{BLUE}; }}
QPlainTextEdit {{ padding:4px; }}
QComboBox {{ padding-right:22px; }}
QComboBox::drop-down {{ width:20px; border:none; border-left:1px solid {LINE2}; background:#f0f0f0; }}
QComboBox::down-arrow, QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image:url(@down.png); width:9px; height:9px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image:url(@up.png); width:9px; height:9px; }}
QSpinBox, QDoubleSpinBox {{ padding-right:20px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width:18px; border:none; border-left:1px solid {LINE2}; background:#f0f0f0; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover, QComboBox::drop-down:hover {{ background:{SEL}; }}
QTableView QLineEdit {{ min-height:0; padding:0 2px; border-radius:0; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{ border-color:{BLUE}; }}
QComboBox QAbstractItemView {{ background:white; border:1px solid {LINE}; selection-background-color:{SEL}; selection-color:{TEXT}; }}
QTabWidget::pane {{ border:1px solid {LINE2}; background:white; top:-1px; }}
QTabBar::tab {{ background:{TAB}; border:1px solid {LINE2}; padding:6px 18px; margin-right:-1px; }}
QTabBar::tab:selected {{ background:{SEL}; border-bottom:2px solid {BLUE}; font-weight:bold; }}
QTableView {{ background:white; alternate-background-color:{ALT}; border:1px solid {LINE2}; gridline-color:#e4e4e4; selection-background-color:{SEL}; selection-color:{TEXT}; }}
QHeaderView::section {{ background:{HEAD}; border:none; border-right:1px solid {LINE2}; border-bottom:1px solid {LINE2}; padding:5px 6px; }}
QProgressBar {{ background:white; border:1px solid {LINE2}; border-radius:2px; text-align:center; height:18px; }}
QProgressBar::chunk {{ background:#8ec5f4; }}
QLabel#sub {{ color:{SUB}; }}
QFrame#bar {{ background:#f3f4f6; border-top:1px solid #dfe2e6; }}
QFrame#head {{ background:#f1f2f4; border-bottom:1px solid #dfe2e6; }}
QToolTip {{ background:#ffffe1; border:1px solid #767676; padding:2px; }}
'''.replace('@', resource('ui', '').replace('\\', '/'))

_S = {
    'edit': '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>',
    'blank1': '<path d="M4 4h7v16H4zM15 4h5v16h-5"/><path d="M13 3v18" stroke-dasharray="2 2"/>',
    'blank2': '<path d="M3 7h6v13H3zM15 7h6v13h-6zM6 4h6M18 4h-3"/><path d="M12 8v12" stroke-dasharray="2 2"/>',
    'clean': '<path d="M6 3h8l4 4v14H6z"/><path d="M9.5 11.5l5 5M14.5 11.5l-5 5"/>',
    'struct': '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M8.5 7.7L20 16M8.5 16.3L20 8"/>',
    'rule': '<path d="M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4"/><path d="M8 10h8M8 14h5"/>',
    'auto': '<path d="M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4"/><path d="M8 16l4-9 4 9M9.5 13h5"/>',
    'layer': '<path d="M12 3l9 5-9 5-9-5zM3 12l9 5 9-5M3 16l9 5 9-5"/>',
    'count': '<path d="M6 3h8l4 4v14H6z"/><path d="M9 11l1.5-1v7M13.5 10h2v3.5h-2V17h2"/>',
    'move': '<path d="M3 6h6l2 2h10v11H3z"/><path d="M8 13.5h8M13 10.500l3 3-3 3"/>',
    'tree': '<path d="M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4"/>',
    'rename': '<path d="M15 4l5 5L9 20H4v-5z"/><path d="M13 6l5 5"/>',
    'open': '<path d="M3 6h6l2 2h10v11H3z"/>', 'home': '<path d="M4 11l8-7 8 7M6 10v10h12V10"/>',
}


def icon(key, size=28, color='#1f2328', width=1.3):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{width}" '
           f'stroke-linecap="round" stroke-linejoin="round">{_S[key]}</svg>')
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size * 2, size * 2))
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def app_icon():
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><path d="M12 4h28l12 12v44H12z" fill="#fff" stroke="#2f5f9f" '
               'stroke-width="3"/><path d="M40 4v12h12" fill="#dcebfa" stroke="#2f5f9f" stroke-width="3"/><path d="M4 36h56" '
               'stroke="#008000" stroke-width="5" stroke-dasharray="8 5"/><path d="M20 25h20M20 47h24" stroke="#2f5f9f" stroke-width="3"/></svg>')
        QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, s, s))
        p.end()
        ic.addPixmap(pm)
    return ic
