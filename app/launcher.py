import os,sys,traceback
from pathlib import Path
os.environ['QT_API']='pyside6'
if sys.platform=='win32':
    for key in ('QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','PYTHONPATH'):os.environ.pop(key,None)
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtGui import QFont,QFontDatabase,QPalette,QColor
from PySide6.QtCore import Qt,QTranslator,QLibraryInfo
def create():
    app=QApplication.instance() or QApplication(sys.argv)
    app.setStyle('Fusion');app.setApplicationName('Rupture Studio')
    app.cn=QTranslator(app)
    if app.cn.load('qtbase_zh_CN',QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):app.installTranslator(app.cn)
    fam=QFontDatabase.families()
    if 'SimSun' not in fam and '宋体' in fam:QFont.insertSubstitution('SimSun','宋体')
    for k in ['Times New Roman','SimSun']:
        if k not in fam and not (k=='SimSun' and '宋体' in fam):raise RuntimeError('请先安装 '+k+' 字体后再启动。')
    f=QFont();f.setFamilies(['Times New Roman','SimSun']);f.setPixelSize(15);app.setFont(f)
    from app import Window,STYLE,ROOT
    import plots
    plots.fonts()
    pal=app.palette()
    for k,c in [('Base','white'),('Button','white'),('Window','#f1f5f8'),('Text','#17344b'),('WindowText','#17344b'),('ButtonText','#17344b')]:pal.setColor(getattr(QPalette.ColorRole,k),QColor(c))
    app.setPalette(pal)
    app.setStyleSheet(STYLE.replace('DESK_ARROW',(ROOT/'down.svg').as_posix())+"""
    QComboBox#mode {font-size:15px; font-weight:bold;background:#e5f6f2;color:#15485a;border:0;padding:10px 6px;}
    QPushButton#tab {border:none;text-align:left;padding:11px;color:#446177;}
    QPushButton#tab:checked {background:#def3ef;color:#076a63;font-weight:bold;}
    QSpinBox,QDoubleSpinBox {background:white;border:1px solid #cfdee6;border-radius:7px;padding:7px;min-width:80px;}
    QTableView {gridline-color:#e1eced;alternate-background-color:#f4f9fa;}
    """)
    return app,Window()
if __name__=='__main__':
    try:
        app,w=create();w.show()
        if '--test' in sys.argv:
            from checks import ui_test
            ui_test(app,w,Path(sys.argv[-1]))
        else:sys.exit(app.exec())
    except Exception:
        if '--test' in sys.argv:raise
        err=traceback.format_exc()
        if QApplication.instance():QMessageBox.critical(None,'启动失败',err)
        else:print(err,file=sys.stderr)
        sys.exit(1)
