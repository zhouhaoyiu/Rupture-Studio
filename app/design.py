from PySide6.QtWidgets import (QFrame,QWidget,QLabel,QPushButton,QHBoxLayout,QVBoxLayout,
    QSizePolicy,QLayout,QButtonGroup,QScrollArea)
from PySide6.QtCore import Qt,QSize,QByteArray
from PySide6.QtGui import QIcon,QPixmap,QPainter
from PySide6.QtSvg import QSvgRenderer

brand="""<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
<rect width="256" height="256" rx="56" fill="#102e43"/>
<path d="M28 164l100 52 100-52" stroke="#528bb0" stroke-width="12" fill="none" stroke-linejoin="round"/>
<path d="M28 131l100 52 100-52" stroke="#42b6b0" stroke-width="12" fill="none" stroke-linejoin="round"/>
<path d="M24 96l104-55 104 55-104 54z" fill="#61dcca"/>
<path d="M65 96h32l11-14 16 34 17-52 11 32h38" fill="none" stroke="#102e43" stroke-width="9" stroke-linejoin="round" stroke-linecap="round"/>
</svg>"""
symbols={
'model':'M2 7L12 2l10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
'source':'M2 12h4l3-8 5 16 3-8h5',
'run':'M2 4h20v13H2z M9 21h6 M12 17v4 M6 11h3l2-4 3 7 2-3h2',
'result':'M3 3v17h18 M7 15l4-6 4 3 6-8',
'set':'M3 7h5m4 0h9 M3 17h10m4 0h4 M12 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
'play':'M6 3.5v17L20 12z',
'folder':'M2 19V5h7l2 3h11v11z M3 11h18',
'save':'M4 3h13l4 4v14H3V3z M8 3v6h8V3 M7 20v-7h10v7',
'add':'M12 4v16 M4 12h16',
'stop':'M5 5h14v14H5z',
'export':'M4 15v5h16v-5 M12 3v12 M7 10l5 5 5-5',
'redo':'M4 11a8 8 0 1 1 2 7 M4 4v7h7',
'cube':'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10',
'check':'M4 12l5 5L20 6',
'help':'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 4 3l-1 1v1 M12 17h.01',
}
def pix(svg,size):
    image=QPixmap(size,size)
    image.fill(Qt.GlobalColor.transparent)
    painter=QPainter(image)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return image
def icon(key,color='#35516a'):
    if key=='brand':return QIcon(pix(brand,256))
    fill=color if key in ['play','stop'] else 'none'
    return QIcon(pix(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" stroke="{color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" fill="{fill}"><path d="{symbols[key]}"/></svg>',64))
def panel(vertical=True,name='',pad=0,space=8):
    obj=QFrame()
    if name:obj.setObjectName(name)
    lay=(QVBoxLayout if vertical else QHBoxLayout)(obj)
    lay.setContentsMargins(*([pad]*4 if type(pad)==int else pad))
    lay.setSpacing(space)
    return obj,lay
def label(text='',style='',wrap=False):
    w=QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if style:w.setObjectName(style)
    w.setWordWrap(wrap)
    return w
def btn(text,callback=None,symbol=None,style='',tip=''):
    b=QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if style:b.setObjectName(style)
    if symbol:
        b.setIcon(icon(symbol,{'go':'#ffffff','nav':'#b1e5e3','danger':'#bf412a','strong':'#ffffff'}.get(style,'#37536c')))
        b.setIconSize(QSize(19,19) if style=='nav' else QSize(16,16))
    if tip:b.setToolTip(tip)
    if callback:b.clicked.connect(lambda checked=False:callback())
    return b
def scroll(w):
    a=QScrollArea()
    a.setWidgetResizable(True)
    a.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    a.setWidget(w)
    a.setFrameShape(QFrame.Shape.NoFrame)
    return a
def group(labels):
    box,lay=panel(False,'segment',3,2)
    box.buttons=QButtonGroup(box)
    for i,t in enumerate(labels):
        b=btn(t,style='seg')
        b.setCheckable(True)
        box.buttons.addButton(b,i)
        lay.addWidget(b)
    box.buttons.button(0).setChecked(True)
    return box
def row(*items,space=8):
    box,lay=panel(False,space=space)
    for child in items:
        if child is None:lay.addStretch(1)
        elif isinstance(child,tuple):lay.addWidget(*child)
        else:lay.addWidget(child)
    return box

STYLE="""
QWidget {font-family:"Times New Roman","SimSun";color:#17344b; font-size:15px;}
QMainWindow, #base { background:#f1f5f8; }
QFrame {border:0; background:transparent;}
QLabel {background:transparent;}
#bar {background:white;border-bottom:1px solid #dce5ea;}
#sidebar {background:#112e42;}
#brand {font-size:23px;font-weight:bold;color:white;}
#brandHint {font-size:13px;color:#aacfda;}
#sidehint {color:#8cafbe;font-size:13px;}
#sidetext {color:#cfe8ec;font-size:14px;}
#card {background:#ffffff;border:1px solid #dce6ec;border-radius:13px;}
#quiet {background:#f1f6f9;border-radius:8px;}
#band {background:#edf7f6;border-radius:8px;}
#title {font-size:24px;font-weight:bold;color:#122f45;}
#sub {font-size:17px;font-weight:bold;color:#193b51;}
#hint {font-size:14px;color:#536b7e;}
#small {font-size:13px;color:#546e83;}
#num {font-size:22px;font-weight:bold;color:#123854;}
#green {color:#086961;font-weight:bold;font-size:14px;}
#station {color:#244a77;font-size:14px;}
#warn {color:#ad4b27;font-size:14px;}
#rule {background:#e2e9ed;max-height:1px;min-height:1px;}
#divider {background:#dce6ec;max-width:1px;min-width:1px;}
QPushButton {border:1px solid #d4e0e7;border-radius:7px;padding:8px 12px;color:#203e56;background:white;font-size:14px;min-height:17px;}
QPushButton:hover {background:#f2f8fa;border-color:#9fbdc6;}
QPushButton:pressed {background:#deedef;}
QPushButton#nav {text-align:left;background:transparent;color:#d5e3ec;font-size:16px;border:0;padding:13px 12px;border-radius:8px;}
QPushButton#nav:hover {background:#1c4259;}
QPushButton#nav:checked {background:#205462;color:white;font-weight:bold;}
QPushButton#go,QPushButton#strong {background:#087c78;border:1px solid #087c78;color:white;font-weight:bold;padding:9px 16px;}
QPushButton#go:hover,QPushButton#strong:hover {background:#006761;}
QPushButton#danger {background:#fff2ec;border-color:#f0cac1;color:#b83e26;}
QPushButton#link {color:#076b69;background:transparent;border:0;padding:6px 4px;}
QPushButton#link:hover {background:#e9f6f6;}
QPushButton:disabled,QPushButton#danger:disabled,QPushButton#go:disabled,QPushButton#strong:disabled {background:#eef2f4;border-color:#d6e2e8;color:#91a4b0;}
#segment {background:#ebf1f5;border-radius:8px;}
QPushButton#seg {border:0;background:transparent;color:#4a6376;padding:6px 11px;border-radius:6px;min-height:17px;font-size:14px;}
QPushButton#seg:checked {background:white;color:#046e6b;font-weight:bold;}
QLineEdit,QComboBox,QPlainTextEdit,QTableWidget {background:#fff;border:1px solid #cfdee6;border-radius:6px;padding:7px 8px;selection-background-color:#bce7e2;selection-color:#12374b;min-height:18px;}
QLineEdit:focus,QComboBox:focus,QPlainTextEdit:focus,QTableWidget:focus {border-color:#0a9089;}
QLineEdit:disabled {background:#f0f3f5;color:#9ab1ba;}
QLineEdit#project {background:transparent;font-weight:bold;border:1px solid transparent;font-size:18px;}
QLineEdit#project:hover,QLineEdit#project:focus {border-color:#b4ced3;background:#fafcfd;}
QComboBox {padding:6px 13px 6px 9px;}
QComboBox::drop-down {border:0;width:23px;background:transparent;}
QComboBox::down-arrow {image:url(DESK_ARROW);width:12px;height:10px;}
QComboBox QAbstractItemView {color:#18384d;background:white;selection-background-color:#d7efec;selection-color:#17465a;}
QTableWidget {padding:0;gridline-color:#e3eaed;alternate-background-color:#f6f9fb;}
QHeaderView::section {border:0;background:#eff5f7;padding:6px;font-size:14px;color:#436077;}
QPlainTextEdit#log {background:#112d40;color:#def0f3;border:none;border-radius:8px;font-size:14px;padding:14px;}
QScrollArea,QScrollArea>QWidget>QWidget {background:transparent;}
QScrollBar:vertical {width:9px;background:transparent;margin:0;}
QScrollBar::handle:vertical {background:#c5d4dc;min-height:32px;border-radius:4px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QProgressBar {border:0;background:#e2edef;border-radius:5px;max-height:10px;min-height:10px;}
QProgressBar::chunk {background:#0e938b;border-radius:5px;}
QSlider::groove:horizontal {height:5px;border-radius:2px;background:#dae5e9;}
QSlider::sub-page:horizontal {background:#089187;}
QSlider::handle:horizontal {width:14px;margin:-5px 0;background:#087d79;border-radius:7px;}
QToolTip {color:#122f45;background:white;padding:5px;border:1px solid #dce5e9;}
"""
