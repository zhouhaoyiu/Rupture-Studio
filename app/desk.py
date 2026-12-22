"""中文 CGFD3D 桌面端。启动入口为 launcher.py。"""
from pathlib import Path
import csv, json, os, sys, time, math
import numpy as np
from PySide6.QtWidgets import (QApplication,QCheckBox,QMainWindow,QStackedWidget,QWidget,QLineEdit,
    QFileDialog,QMessageBox,QProgressBar,QSlider,QTableWidget,QTableWidgetItem,QHeaderView,
    QComboBox,QPlainTextEdit,QSizePolicy,QButtonGroup,QAbstractItemView,QInputDialog)
from PySide6.QtCore import Qt,QTimer,QSettings,QStandardPaths,QUrl,QSize
from PySide6.QtGui import QFont,QFontDatabase,QDesktopServices,QKeySequence,QShortcut,QPalette,QColor
from design import panel,label,btn,scroll,group,row,STYLE,icon,pix,brand
import model,engine,plots,results,native
from fileview import Explorer
from gallery import Gallery
from PySide6.QtCore import QTranslator,QLibraryInfo
from studio import Studio
import re

DEMO=engine.ROOT/'demo'
def combo(values):
    c=QComboBox()
    c.addItems(values)
    return c
def rule(horizontal=True):
    return label('','rule' if horizontal else 'divider')
def line(text=''):
    w=QLineEdit(str(text))
    w.setMinimumWidth(44)
    w.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
    return w
def datafield(title,w):
    box,l=panel(space=6)
    l.addWidget(label(title,'hint'))
    l.addWidget(w)
    return box
def wrap(f):
    def go(self,*a,**k):
        try:return f(self,*a,**k)
        except Exception as err:
            QMessageBox.warning(self,'请检查',str(err))
    return go

class Desk(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('CGFD3D   ·   三维地震波模拟')
        self.setWindowIcon(icon('brand'))
        self.setMinimumSize(1000,670)
        screen=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1330,screen.width()-40),min(845,screen.height()-50))
        self.settings=(QSettings(os.environ['CGFD_DESK_PREFS'],QSettings.Format.IniFormat) if os.getenv('CGFD_DESK_PREFS') else QSettings('SeismicTools','RuptureForward'))
        self.job=None
        self.rundir=None
        self.resdir=None
        self.page=0
        self.edits={}
        self.dirty=False
        self.loading=True
        self.lastfile=None
        self.rawdirty=False
        self.use_raw=False
        self.start_time=None
        self.progress_step=None
        self.debounce=QTimer(self,interval=230,singleShot=True)
        self.debounce.timeout.connect(self.preview)
        self.clock=QTimer(self,interval=400)
        self.clock.timeout.connect(self.timing)

        base,body=panel(False,'base',0,0)
        self.setCentralWidget(base)
        side,left=panel(True,'sidebar',(13,18,13,20),6)
        side.setFixedWidth(186)
        sign=label()
        logo=pix(brand,92)
        logo.setDevicePixelRatio(2.)
        sign.setPixmap(logo)
        left.addWidget(row(sign,label('CGFD3D','brand'),space=2))
        left.addWidget(label('   三维地震波模拟','brandHint'))
        left.addSpacing(31)
        left.addWidget(label('   工程','sidehint'))
        self.nav=QButtonGroup(self)
        for n,(title,sym) in enumerate([('模型与网格','model'),('震源与台站','source'),('运行监控','run'),('结果分析','result'),('计算设置','set')]):
            if n==2:
                raw=btn('  高级建模',None,'folder','nav')
                raw.setCheckable(True)
                self.nav.addButton(raw,5)
                left.addWidget(raw)
            if n==4:
                left.addStretch()
                left.addWidget(btn('  输入与输出',self.guide,'result','nav'))
                left.addWidget(btn('  使用说明',self.help,'help','nav'))
            b=btn('  '+title,None,sym,'nav')
            b.setCheckable(True)
            self.nav.addButton(b,n)
            left.addWidget(b)
        self.nav.idClicked.connect(self.go)
        left.addSpacing(12)
        left.addWidget(label('   DESK     /     2.0','sidehint'))
        body.addWidget(side)
        content,right=panel(pad=0,space=0)
        body.addWidget(content,1)
        bar,bl=panel(False,'bar',(21,14,24,14),9)
        self.name=line()
        self.name.setObjectName('project')
        self.rawtitle=label('高级    /    山丘波场模拟','sub')
        self.rawtitle.setMinimumWidth(80)
        self.rawtitle.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.name.setMaxLength(64)
        self.name.setToolTip('单击修改工程名称')
        self.name.textChanged.connect(self.change)
        self.ind=label('','green')
        bl.addWidget(self.name,1)
        bl.addWidget(self.rawtitle,1)
        bl.addWidget(self.ind)
        bl.addWidget(btn('新建',self.new,'add'))
        bl.addWidget(btn('打开',self.open,'folder'))
        bl.addWidget(btn('保存',self.save,'save'))
        self.runButton=btn(' 开始计算',self.start,'play','go')
        bl.addWidget(self.runButton)
        right.addWidget(bar)
        center,cl=panel(pad=(22,17,22,18),space=14)
        right.addWidget(center,1)
        self.heading=label('','title')
        self.subheading=label('','hint')
        self.export=btn('导出计算文件',self.exportcase,'export')
        cl.addWidget(row(self.heading,self.subheading,None,self.export,space=14))
        self.stack=QStackedWidget()
        cl.addWidget(self.stack,1)
        for page in (self.editor(),self.monitor(),self.analysis(),self.preferences(),self.native_page()):
            self.stack.addWidget(page)
        self.populate(model.example())
        self.go(0)
        self.ever_saved=False
        self.showengine()
        if not engine.WIN and self.exe.text() and not self.settings.value('solver',''):
            self.settings.setValue('solver',self.exe.text())
        for key,fn in [('Ctrl+S',self.save),('Ctrl+Shift+S',lambda:self.save(True)),('Ctrl+O',self.open),('Ctrl+N',self.new)]:
            QShortcut(QKeySequence(key),self,activated=fn)
    def go(self,n):
        self.page=n
        if n in (0,1,5):self.use_raw=n==5
        self.rawtitle.setVisible(self.use_raw)
        self.name.setVisible(not self.use_raw)
        self.ind.setText('未保存' if (self.rawdirty if self.use_raw else self.dirty) else '')
        self.runButton.setText(' 运行高级算例' if self.use_raw else ' 开始计算')
        self.nav.button(n).setChecked(True)
        self.heading.setText(['模型与网格','震源与台站','运行监控','结果分析','计算设置','高级建模'][n])
        self.subheading.setText(['各向同性弹性介质','计算网格坐标','本地计算任务','SAC 记录与 NetCDF 全域结果','Windows 通过 WSL2 运行' if engine.WIN else '本机运行','独立算例  ·  全参数表单'][n])
        self.export.setVisible(n<2 or n==5)
        self.stack.setCurrentIndex(max(0,n-1))
        if n!=3:self.pause()
        if n<2:
            self.options.setCurrentIndex(n)
            self.positionMode.setVisible(n==1)
            self.mode.buttons.button(n).setChecked(True)
            self.preview()
        if n==3 and not self.resdir:self.load_result(DEMO)
    def inputs(self,*pairs):
        items=[]
        for key,description in pairs:
            w=line()
            self.edits[key]=w
            w.textChanged.connect(self.change)
            items.append((datafield(description,w),1))
        return row(*items,space=10)
    def editor(self):
        container,l=panel(False,space=16)
        left,al=panel(space=13)
        l.addWidget(left,1)
        box,lay=panel(True,'card',16,9)
        self.mode=group(['三维','俯视'])
        self.mode.buttons.idClicked.connect(lambda n:self.preview())
        self.resetangle=btn('',self.resetview,'redo',tip='恢复默认视角')
        self.resetangle.setFixedWidth(36)
        self.focusMode=btn('展开',self.focusMap)
        self.positionMode=combo(['添加台站','移动震源'])
        lay.addWidget(row(label('模型预览','sub'),None,self.positionMode,self.mode,self.resetangle,self.focusMode))
        self.canvas=plots.Terrain()
        self.canvas.picked.connect(self.pick)
        lay.addWidget(self.canvas,1)
        self.orbit=row(None,btn('正面',lambda:self.canvas.view(0,7)),btn('侧面',lambda:self.canvas.view(90,7)),btn('俯看',lambda:self.canvas.view(0,89.9)),btn('缩小',lambda:self.canvas.scale(.8)),btn('放大',lambda:self.canvas.scale(1.25)),None,space=4)
        lay.addWidget(self.orbit)
        self.drawHint=label('','hint',True)
        self.drawHint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.drawHint)
        lay.addWidget(rule())
        self.modelInfo=label('','small')
        lay.addWidget(row(label('★ 震源投影','warn'),label('▼ 台站投影','station'),None,self.modelInfo))
        al.addWidget(box,1)
        info,il=panel(False,'card',(16,13,16,13),13)
        self.stats=[]
        for name in ['网格点数','时窗 / s','台站数','MPI 进程']:
            if self.stats:il.addWidget(rule(False))
            field,lines=panel(space=3)
            stat=label('','num')
            self.stats.append(stat)
            lines.addWidget(label(name,'hint'))
            lines.addWidget(stat)
            il.addWidget(field,2 if len(self.stats)==1 else 1)
        al.addWidget(info)
        self.overview=info
        self.options=QStackedWidget()
        self.options.setFixedWidth(350)
        l.addWidget(self.options)
        grid,g=panel(True,'card',16,13)
        self.section=group(['网格','介质','时间与输出'])
        g.addWidget(self.section)
        self.groups=QStackedWidget()
        self.section.buttons.idClicked.connect(self.groups.setCurrentIndex)
        g.addWidget(self.groups,1)
        main,gl=panel(pad=(2,3,5,2),space=15)
        self.terrain=combo(['高斯山丘','平坦地表','高程矩阵 CSV'])
        self.elevation=None
        self.terrain.currentIndexChanged.connect(self.change)
        gl.addWidget(label('地表形态','sub'))
        gl.addWidget(self.terrain)
        self.hillfields=self.inputs(('height','高度 / m'),('sigma','标准差 / m'))
        gl.addWidget(self.hillfields)
        self.importtopo,topol=panel()
        topol.addWidget(btn('导入高程矩阵',self.readtopo,'folder'))
        topol.addWidget(label('无表头，单位为米。列向右为 X 增大，行向下为 Y 增大。','small',True))
        gl.addWidget(self.importtopo)
        gl.addWidget(rule())
        gl.addWidget(label('计算网格','sub'))
        gl.addWidget(self.inputs(('nx','X 点数'),('ny','Y 点数'),('nz','Z 点数')))
        gl.addWidget(self.inputs(('dx','标称间距 / m'),('absorb','吸收层点数')))
        gl.addWidget(label('顶面为自由表面。侧面和底部使用指数吸收边界，吸收层计入网格点数。','hint',True))
        gl.addStretch()
        self.groups.addWidget(scroll(main))
        med,ml=panel(pad=(2,3,5,2),space=16)
        ml.addWidget(label('均匀弹性介质','sub'))
        ml.addWidget(self.inputs(('vp','P 波速度 / (m/s)'),('vs','S 波速度 / (m/s)')))
        ml.addWidget(self.inputs(('density','密度 / (kg/m³)')))
        ml.addWidget(rule())
        ml.addWidget(label('介质参数用于整个计算域。修改默认值后，自动生成均匀的层状介质文件 medium.md3lay。','hint',True))
        self.wavelength=label('','green',True)
        ml.addWidget(self.wavelength)
        ml.addStretch()
        self.groups.addWidget(scroll(med))
        timing,tl=panel(pad=(2,3,5,2),space=15)
        tl.addWidget(label('时间推进','sub'))
        tl.addWidget(self.inputs(('dt','时间步长 / s'),('steps','时间步数')))
        tl.addWidget(label('时间步长由求解器检查。SAC 序列含起点，点数比时间步数多 1。','hint',True))
        tl.addWidget(rule())
        self.sectionOutput=QCheckBox('保存经过震源的竖直切片  /  每步')
        self.sectionOutput.toggled.connect(self.change)
        tl.addWidget(self.sectionOutput)
        tl.addWidget(label('地表速度快照','sub'))
        tl.addWidget(self.inputs(('stride','每隔几步保存'),('sample','水平采样间隔 / 点')))
        tl.addWidget(label('每个台站输出三分量速度记录，波场以 NetCDF 文件分块保存。','hint',True))
        tl.addWidget(rule())
        tl.addWidget(label('MPI 区域划分','sub'))
        tl.addWidget(self.inputs(('px','X 方向进程'),('py','Y 方向进程')))
        tl.addStretch()
        self.groups.addWidget(scroll(timing))
        self.validHint=label('','green',True)
        g.addWidget(rule())
        g.addWidget(self.validHint)
        self.options.addWidget(grid)
        src,sl=panel(True,'card',15,10)
        self.srcSection=group(['震源参数','台站列表'])
        sl.addWidget(self.srcSection)
        self.srcGroups=QStackedWidget()
        sl.addWidget(self.srcGroups,1)
        self.srcSection.buttons.idClicked.connect(self.srcGroups.setCurrentIndex)
        srcform,fl=panel(pad=(2,4,5,2),space=13)
        self.kind=combo(['集中力源','矩张量源'])
        self.kind.currentIndexChanged.connect(self.change)
        fl.addWidget(label('震源位置','sub'))
        fl.addWidget(self.inputs(('sx','X 索引'),('sy','Y 索引'),('sz','深度 / 点')))
        fl.addWidget(label('索引从 0 开始，深度从当地地表向下数。','hint',True))
        fl.addWidget(rule())
        fl.addWidget(label('Ricker 子波','sub'))
        fl.addWidget(self.inputs(('freq','主频 / Hz'),('delay','峰值延迟 / s')))
        fl.addWidget(label('时程长度为峰值延迟的 2 倍。','hint'))
        fl.addWidget(self.kind)
        self.force=self.inputs(('f0','Fx / N'),('f1','Fy / N'),('f2','Fz / N'))
        fl.addWidget(self.force)
        self.moment,mml=panel()
        mml.addWidget(self.inputs(('m0','Mxx'),('m1','Myy'),('m2','Mzz')))
        mml.addWidget(self.inputs(('m3','Myz'),('m4','Mxz'),('m5','Mxy')))
        mml.addWidget(label('按 CGFD3D 的直接分量顺序输入。','hint',True))
        fl.addWidget(self.moment)
        fl.addStretch()
        self.srcGroups.addWidget(scroll(srcform))
        station,st=panel(pad=1,space=12)
        st.addWidget(label('点击俯视图添加台站，双击表格修改。深度 0 对应当地地表。','hint',True))
        self.table=QTableWidget(0,4)
        self.table.setHorizontalHeaderLabels(['站名','X','Y','深度'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(self.change)
        st.addWidget(self.table,1)
        st.addWidget(row(btn('添加',lambda:self.addstation(),'add'),btn('移除选中',self.removeStation),None))
        st.addWidget(row(btn('导入 CSV',self.import_stations),btn('导出 CSV',self.export_stations),None))
        self.srcGroups.addWidget(station)
        self.srcHint=label('','green',True)
        sl.addWidget(rule())
        sl.addWidget(self.srcHint)
        self.options.addWidget(src)
        return container
    def focusMap(self):
        expand=not self.options.isHidden()
        self.options.setVisible(not expand)
        self.overview.setVisible(not expand)
        self.focusMode.setText('收起' if expand else '展开')
    def resetview(self):
        self.canvas.view()
    def change(self,*unused):
        if self.loading:return
        self.dirty=True
        self.ind.setText('未保存')
        self.debounce.start()
    def populate(self,p):
        self.loading=True
        self.name.setText(p['name'])
        for k,w in self.edits.items():
            if k in p:v=p[k]
            else:v=p['force' if k[0]=='f' else 'moment'][int(k[1])]
            if abs(v)>=1e7:
                a,b=format(v,'.15e').split('e')
                w.setText(a.rstrip('0').rstrip('.')+'e'+str(int(b)))
            else:w.setText(str(v))
        self.sectionOutput.setChecked(p['section'])
        self.elevation=p.get('elevation')
        self.terrain.setCurrentIndex(['hill','flat','csv'].index(p['terrain']))
        self.kind.setCurrentIndex(int(p['kind']=='moment'))
        self.putrows(p['stations'])
        self.loading=False
        self.dirty=False
        self.ind.setText('')
        self.preview()
    def putrows(self,rows):
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for i,station in enumerate(rows):
            for j,s in enumerate(station):self.table.setItem(i,j,QTableWidgetItem(str(s)))
        self.table.blockSignals(False)
    def stationrows(self):
        data=[]
        for i in range(self.table.rowCount()):
            try:
                row=[self.table.item(i,j).text().strip() for j in range(4)]
                data.append([row[0],*map(int,row[1:])])
            except Exception:raise ValueError(f'台站表第 {i+1} 行有空值或非整数坐标。')
        return data
    def project(self):
        p=model.example()
        p.update(section=self.sectionOutput.isChecked(),name=self.name.text().strip(),terrain=['hill','flat','csv'][self.terrain.currentIndex()],
                 elevation=self.elevation if self.terrain.currentIndex()==2 else None,
                 kind='moment' if self.kind.currentIndex() else 'force',stations=self.stationrows())
        for k,w in self.edits.items():
            try:
                if k in p:p[k]=(int if k in 'nx ny nz sx sy sz steps px py sample stride absorb'.split() else float)(w.text().strip())
                else:p['force' if k[0]=='f' else 'moment'][int(k[1])]=float(w.text().strip())
            except ValueError:raise ValueError(f'请检查 {k} 的数值格式。')
        return model.validate(p)
    @wrap
    def readtopo(self):
        file=QFileDialog.getOpenFileName(self,'选择等间距高程矩阵','','CSV (*.csv)')[0]
        if not file:return
        a=np.loadtxt(file,delimiter=',',encoding='utf-8-sig')
        if a.ndim!=2 or min(a.shape)<24 or a.size>4_000_000 or not np.isfinite(a).all():
            raise ValueError('须为有限数值矩阵，每个方向至少 24 点，最多 400 万点。')
        self.elevation=a.tolist()
        self.edits['nx'].setText(str(a.shape[1]))
        self.edits['ny'].setText(str(a.shape[0]))
        self.change()
    def preview(self):
        self.importtopo.setVisible(self.terrain.currentIndex()==2)
        self.hillfields.setVisible(self.terrain.currentIndex()!=2)
        for key in ('height','sigma'):self.edits[key].setEnabled(not self.terrain.currentIndex())
        self.moment.setVisible(bool(self.kind.currentIndex()))
        self.force.setVisible(not self.kind.currentIndex())
        plan=self.mode.buttons.checkedId()==1
        self.resetangle.setVisible(not plan)
        self.orbit.setVisible(not plan)
        self.positionMode.setVisible(self.page==1 and plan)
        try:
            p=self.project()
            for w,v in zip(self.stats,[f"{p['nx']*p['ny']*p['nz']:,}",f"{p['steps']*p['dt']:.4g}",str(len(p['stations'])),str(p['px']*p['py'])]):
                w.setText(v)
            self.modelInfo.setText(f"{p['nx']} × {p['ny']} × {p['nz']}    /    {p['dx']:g} m")
            self.wavelength.setText(f"主频对应的 S 波波长约为 {p['vs']/p['freq']:.1f} m，约含 {p['vs']/p['freq']/p['dx']:.1f} 个标称网格间距。")
            if self.page<2:self.canvas.draw_model(p,plan)
            self.drawHint.setText(('白色虚线内为非吸收区，点击可布设台站或震源' if self.page==1 else '白色虚线内为非吸收区') if plan else '左拖旋转，右拖平移，滚轮缩放，双击复位。高程放大、深度压缩。')
            msg='参数格式已检查'
            if p['vp']*p['dt']>p['dx']*.7:msg='步长偏大，建议检查稳定性。'
            elif p['vs']/p['freq']/p['dx']<6:msg='主频对应的 S 波每波长不足 6 点，请检查离散误差。'
            elif p['steps']*p['dt']<2*p['delay']:msg='模拟时窗短于震源时程。'
        except Exception as e:
            msg=str(e)
            self.drawHint.setText('参数不完整，预览保留上次有效模型')
        for lab in (self.validHint,self.srcHint):
            lab.setText(msg)
            lab.setStyleSheet('color:#08746d;' if msg=='参数格式已检查' else 'color:#ad4b27;')
    @wrap
    def pick(self,x,y):
        if self.page!=1:return
        if self.positionMode.currentIndex()==1:
            self.edits['sx'].setText(str(x))
            self.edits['sy'].setText(str(y))
            self.srcSection.buttons.button(0).click()
        else:
            self.srcSection.buttons.button(1).click()
            self.addstation(x,y)
    @wrap
    def addstation(self,x=None,y=None):
        rows=self.stationrows()
        i=1
        while 'r'+str(i) in [r[0].lower() for r in rows]:i+=1
        if x is None:x,y=int(self.edits['nx'].text())//2,int(self.edits['ny'].text())//2
        rows.append(['r'+str(i),x,y,0])
        self.putrows(rows)
        self.table.selectRow(len(rows)-1)
        self.table.scrollToBottom()
        self.change()
    def removeStation(self):
        for r in sorted({s.row() for s in self.table.selectedIndexes()},reverse=True):self.table.removeRow(r)
        self.change()
    @wrap
    def import_stations(self):
        path=QFileDialog.getOpenFileName(self,'选择台站文件，列为 name,x,y,depth','','CSV (*.csv)')[0]
        if not path:return
        with open(path,encoding='utf-8-sig',newline='') as f:
            rows=[r for r in csv.reader(f) if r]
        if rows and rows[0][0].lower() in ['name','station','站名']:rows.pop(0)
        if not rows or any(len(r)!=4 for r in rows):raise ValueError('每行需要四列，分别是站名、X、Y、深度。')
        rows=[[r[0],*map(int,r[1:])] for r in rows]
        if len(rows)>10000:raise ValueError('至多导入 10000 个台站。')
        self.putrows(rows)
        self.change()
    @wrap
    def export_stations(self):
        rows=self.project()['stations']
        path=QFileDialog.getSaveFileName(self,'保存台站表','stations.csv','CSV (*.csv)')[0]
        if path:
            with open(path,'w',encoding='utf-8-sig',newline='') as f:csv.writer(f).writerows([['name','x','y','depth'],*rows])
    def monitor(self):
        box,lay=panel(True,'card',20,14)
        self.runTitle=label('等待计算','sub')
        self.stopButton=btn('停止计算',self.stop,'stop','danger')
        self.stopButton.setEnabled(False)
        self.openDir=btn('打开运行目录',self.reveal,'folder')
        self.openDir.setEnabled(False)
        lay.addWidget(row(self.runTitle,None,self.openDir,self.stopButton))
        self.progress=QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0,100)
        self.progress.setValue(0)
        lay.addWidget(self.progress)
        self.clockLabel=label('','hint')
        self.progressLabel=label('点击右上角的“开始计算”运行当前工程。','hint')
        lay.addWidget(row(self.progressLabel,None,self.clockLabel))
        self.log=QPlainTextEdit()
        self.log.setObjectName('log')
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.log.setPlaceholderText('求解器输出将显示在这里。')
        lay.addWidget(self.log,1)
        self.runNote=label('每次计算都使用独立目录，保留参数、日志与结果。','hint',True)
        self.viewButton=btn('查看本次结果',self.latest,style='strong')
        self.viewButton.setEnabled(False)
        lay.addWidget(row((self.runNote,1),self.viewButton))
        return box
    def reveal(self):
        if self.rundir:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.rundir)))
    def active(self):
        return bool(self.job and self.job.isRunning())
    def stop(self):
        if self.active() and QMessageBox.question(self,'停止计算','将终止本次计算，并保留已写入的文件。继续吗？')==QMessageBox.StandardButton.Yes:
            self.job.cancelled=True
            self.stopButton.setEnabled(False)
            self.runTitle.setText('正在停止 …')
    @wrap
    def launch(self,kind):
        if self.active():return
        p=None if kind=='test' else (self.rawproject() if self.use_raw else self.project())
        cfg=self.config()
        if not cfg['root']:raise ValueError('请先选择计算工作目录。')
        if kind!='export' and (not cfg['exe'] or (not engine.WIN and not Path(cfg['exe']).is_file())):
            self.go(4)
            raise ValueError('请在计算设置中指定求解器。无需配置求解器即可查看内置示例和导出文件。')
        if kind=='solve':
            if 'native' in p and native.parse(p['native']).get('output_all'):
                if QMessageBox.question(self,'完整波场','每步写出所有分块，可能占用大量磁盘空间。确认继续？')!=QMessageBox.StandardButton.Yes:return
            size=(p['nx']+6*p['px'])*(p['ny']+6*p['py'])*(p['nz']+6)
            volume=p['nx']*p['ny']*p['nz']
            if volume>=8_000_000 or p['steps']>50000:
                if QMessageBox.question(self,'较大算例',f"仅四级、九分量单精度波场数组就约需 {size*4*9*4/1024**3:.2f} GiB，另需网格、介质和输出空间。确认继续？")!=QMessageBox.StandardButton.Yes:return
            if Path(cfg['exe']).name!=engine.FIXED:
                if QMessageBox.question(self,'外部求解器','已选择自行指定的程序。原始版本 2450429 的自由表面镜像计算存在越界读取。请确认已核对程序来源和版本。继续？')!=QMessageBox.StandardButton.Yes:return
        self.remember()
        if kind!='test':
            self.go(2)
            self.log.clear()
            self.rundir=None
            self.live_steps,self.live_dt=p['steps'],p['dt']
            self.progress.setRange(0,p['steps']+1 if p['steps'] else 0)
            self.progress.setValue(0)
            self.openDir.setEnabled(False)
            self.viewButton.setEnabled(False)
            self.stopButton.setEnabled(kind=='solve')
            self.progressLabel.setText('准备中 …')
            self.runTitle.setText(('导出输入文件' if kind=='export' else '计算中')+'   /   '+p['name'][:27])
            self.runNote.setText('计算使用启动时的参数。后续编辑将在下次运行生效。')
            self.start_time=time.monotonic()
            self.clock.start()
            self.timing()
        else:
            self.envHint.setText('正在检查求解器和 MPI …')
        self.runButton.setEnabled(False)
        self.testButton.setEnabled(False)
        self.export.setEnabled(False)
        self.job=engine.Job(cfg,p,kind=='export')
        self.job.report.connect(self.appendlog)
        self.job.autostep.connect(self.auto)
        self.job.progress.connect(self.onstep)
        self.job.completed.connect(self.completed)
        self.job.start()
    def start(self):self.launch('solve')
    def exportcase(self):self.launch('export')
    def appendlog(self,text):
        if self.job.p is not None:self.log.appendPlainText(text)
    def timing(self):
        self.clockLabel.setText(f'已用时   {time.monotonic()-self.start_time:.1f} s')
    def auto(self,record):
        value=record.split('=')[1].strip()
        if 'nt_total' in record:
            self.live_steps=max(0,int(value)-1)
            self.progress.setRange(0,self.live_steps+1)
        else:self.live_dt=float(value)
    def onstep(self,n):
        total=self.live_steps
        self.progress.setValue(n)
        stamp=f'     ·     {n*self.live_dt:.5g} s' if self.live_dt>0 else ''
        self.progressLabel.setText(f'求解器时间步   {n} / {total or "自动"}'+stamp)
    def completed(self,status,detail,directory):
        self.clock.stop()
        for b in (self.runButton,self.testButton,self.export):b.setEnabled(True)
        self.stopButton.setEnabled(False)
        if self.job.p is None:
            self.envHint.setText(('检测通过   ' if status=='ready' else '检测失败   ')+detail)
            return
        self.timing()
        if not self.progress.maximum():self.progress.setRange(0,1)
        self.runTitle.setText(dict(done='计算结束',failed='计算或输出检查失败',stopped='已停止',exported='已导出输入文件')[status])
        self.log.appendPlainText('\n'+detail)
        self.runNote.setText(detail)
        self.rundir=Path(directory) if directory else None
        self.openDir.setEnabled(bool(directory))
        self.viewButton.setEnabled(status=='done')
        if status in ('done','exported'):
            self.progress.setValue(self.progress.maximum())
            self.progressLabel.setText('已检查三分量速度记录和地表首末帧' if status=='done' else '已生成可供求解器读取的输入文件')
        elif status=='failed':self.progressLabel.setText('请检查日志与计算设置')
        if status=='done':
            if 'native' in self.job.p:
                self.progressLabel.setText('已检查 SAC 记录和 NetCDF 文件头')
            self.load_result(Path(directory))
        elif status=='stopped':self.progressLabel.setText('已停止')
    def latest(self):
        if self.rundir:
            self.go(3)
            self.load_result(self.rundir)
    def preferences(self):
        form,l=panel(True,'card',23,15)
        l.addWidget(label('求解环境','sub'))
        self.exe=line(self.settings.value('solver','') or engine.locate())
        if not engine.WIN and not Path(self.exe.text()).is_file():self.exe.setText(engine.locate())
        self.distro=line(self.settings.value('distro',''))
        if engine.WIN:
            self.distro.setPlaceholderText('留空使用默认发行版，例如 Ubuntu')
            l.addWidget(datafield('WSL2 发行版名称',self.distro))
            l.addWidget(datafield('Linux 内的求解器路径',self.exe))
            note='先在 WSL2 安装 Open MPI、NetCDF 和 Python 3。可运行随包的“配置求解器.cmd”，从已有 CGFD3D 源码编译。工作目录请选择 Windows 本地磁盘。'
        else:
            l.addWidget(datafield('CGFD3D 可执行文件',row((self.exe,1),btn('选择程序',self.chooseexe,'folder'))))
            note='使用本机 Open MPI 调用程序。可选择独立修正版 cgfd3d_surface_v1 或你自己的可执行文件。'
        l.addWidget(label(note,'hint',True))
        l.addWidget(rule())
        self.root=line(self.settings.value('workdir','') or str(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))/'CGFD3D-Runs'))
        l.addWidget(datafield('计算工作目录',row((self.root,1),btn('选择目录',self.chooseroot,'folder'))))
        l.addWidget(label('每次启动会创建新的 run_ 时间戳目录。工程保存为 .cgfd 文件，可在两种系统间交换。','hint',True))
        self.testButton=btn('检测求解环境',lambda:self.launch('test'),'check','strong')
        l.addWidget(row(self.testButton,btn('保存设置',self.remember,'save'),None))
        self.envHint=label('','green',True)
        self.envHint.setMinimumWidth(0)
        self.envHint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        l.addWidget(self.envHint)
        l.addWidget(rule())
        l.addWidget(label('关于计算版本','sub'))
        l.addWidget(label('独立修正版调整了 2450429 版自由表面镜像点的读取方式，保留原始代码。结果与原版可能有差别。界面核查文件完整性和部分异常值，物理精度需用独立算例验证。','hint',True))
        l.addStretch()
        return scroll(form)
    def showengine(self):
        if engine.WIN:self.envHint.setText('可先在结果分析中查看合成示例。')
        elif self.exe.text():self.envHint.setText('已定位 '+Path(self.exe.text()).name+'，开始计算前将检测运行环境。')
        else:self.envHint.setText('请选择求解器。可先在结果分析中查看示例。')
    def chooseexe(self):
        path=QFileDialog.getOpenFileName(self,'选择求解器',self.exe.text())[0]
        if path:self.exe.setText(path)
    def chooseroot(self):
        path=QFileDialog.getExistingDirectory(self,'选择运行目录',self.root.text())
        if path:self.root.setText(path)
    def config(self):
        return dict(exe=self.exe.text().strip(),root=self.root.text().strip(),distro=self.distro.text().strip())
    def remember(self):
        for key,val in zip(['solver','workdir','distro'],[self.exe,self.root,self.distro]):self.settings.setValue(key,val.text().strip())
        self.settings.sync()
        self.envHint.setText('已保存当前设置。')
    def analysis(self):
        card,l=panel(True,'card',16,10)
        self.resTitle=label('','sub')
        self.resTitle.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        l.addWidget(row((self.resTitle,1),btn('山丘示例',lambda:self.load_result(DEMO)),btn('断层示例',lambda:self.load_result(DEMO/'finite')),btn('打开结果',self.browse_result,'folder'),btn('原始文件',self.inspect),btn('导出图片',self.saveplot,'export')))
        l.addWidget(rule())
        self.gallery=Gallery()
        self.plotMode=self.gallery.tabs
        l.addWidget(self.gallery,1)
        return card
    @wrap
    def inspect(self,path=None):
        self.pause()
        if not path and self.resdir:path=self.resdir
        if not path:path=QFileDialog.getExistingDirectory(self,'选择 SAC 或 NetCDF 目录',str(self.resdir or self.root.text()))
        if not path:return
        d=Path(path)
        explorer=Explorer(d/'output' if (d/'output').is_dir() else d,self)
        explorer.exec()
        explorer.deleteLater()
    def browse_result(self):
        path=QFileDialog.getExistingDirectory(self,'选择运行目录或输出目录',self.root.text())
        if path:self.load_result(Path(path))
    @wrap
    def load_result(self,d):
        self.pause()
        d=Path(d)
        if d.name=='output':d=d.parent
        if not (d/'case.json').exists():
            candidate=[p for p in d.glob('*.json') if 'number_of_total_grid_points_x' in p.read_text(encoding='utf-8-sig')]
            if len(candidate)!=1:return self.inspect(d)
            case=candidate[0]
        else:case=d/'case.json'
        q=native.parse(case.read_text(encoding='utf-8-sig'))
        if (d/'run.json').is_file():
            meta=json.loads((d/'run.json').read_text(encoding='utf8'))
            if meta.get('status')!='done':raise ValueError('该目录未通过运行与输出检查。'+meta.get('detail',''))
        name=model.load(d/'project.cgfd')['name'] if (d/'project.cgfd').exists() else d.name
        if d==DEMO/'finite':name='合成示例    /    双子断层与分层介质'
        folder=d/'output' if (d/'output').is_dir() else d
        self.resdir=d
        self.resTitle.setText(('合成示例    /    ' if d==DEMO else '')+name)
        self.resTitle.setToolTip(str(d))
        self.gallery.load(folder,q)
    def pause(self):self.gallery.pause()
    @wrap
    def saveplot(self):
        self.pause()
        if self.gallery.export_data is None:raise ValueError('没有可导出的图。')
        path=QFileDialog.getSaveFileName(self,'保存当前图','CGFD3D.png','PNG (*.png)')[0]
        if path:self.gallery.fig.figure.savefig(path,dpi=280,bbox_inches='tight')
    def native_page(self):
        self.studio=Studio(self,DEMO)
        return self.studio
    def guide(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(engine.ROOT/'guide.html')))
    def rawchange(self):
        self.rawdirty=True
        if self.use_raw:self.ind.setText('未保存')
        self.studio.info.setText('输入已更改。运行前可核对输入，也可先保存工程草稿。')
    def rawproject(self):
        return self.studio.project()
    @wrap
    def checkraw(self):
        p=self.rawproject()
        q,files=native.stage(p,None,True)
        self.studio.info.setText(f"{p['nx']} × {p['ny']} × {p['nz']}    /    {p['px']*p['py']} 个进程    /    {len(files)} 个输入文件    /    {len(q.get('snapshot',[]))} 组快照。已核对格式和引用，稳定性由求解器检查。")
    def discardraw(self):
        if not self.rawdirty:return True
        r=QMessageBox.question(self,'高级算例','保存高级算例的修改吗？',QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel)
        if r==QMessageBox.StandardButton.Save:return bool(self.saveraw())
        return r==QMessageBox.StandardButton.Discard
    def pickraw(self):
        path=QFileDialog.getOpenFileName(self,'打开高级工程或原生主参数文件','','CGFD3D (*.cgfdx *.json)')[0]
        if path:self.readraw(Path(path))
    @wrap
    def readraw(self,path):
        if not self.discardraw():return
        self.studio.read(path)
        self.rawtitle.setText('高级    /    '+(self.studio.val('title') if path.suffix=='.cgfdx' else path.name))
        self.rawdirty=False
        self.go(5)
    @wrap
    def saveraw(self):
        path=QFileDialog.getSaveFileName(self,'保存高级工程','model.cgfdx','CGFD3D (*.cgfdx)')[0]
        if not path:return False
        dest=Path(path)
        if dest.suffix.lower()!='.cgfdx':dest=dest.with_suffix('.cgfdx')
        if (dest.parent/'run.json').exists():raise ValueError('请另存到运行记录之外的目录。')
        model.dump(dest,self.studio.payload())
        self.rawdirty=False
        self.ind.setText('已保存')
        self.rawtitle.setText('高级    /    '+dest.name)
        self.studio.info.setText('已保存可编辑工程。外部文件仍按路径引用。使用“导出计算文件”复制全部输入。')
        return True
    def help(self):
        QMessageBox.information(self,'CGFD3D Desk  2.0',
            '高级建模\n用左侧分类设置复杂介质、六面边界、分布式震源、测线、切片与快照。高级工程保存为 .cgfdx。点“从基础模型载入”独立复制基础页的数据。\n\n'
            '先看示例\n在“结果分析”切换台站波形和地表波场。示例由独立修正版计算，使用合成山丘、均匀弹性介质和 Ricker 垂直力源。\n\n'
            '新建工程\n单击顶栏修改名称。在“模型与网格”设置网格、介质与时间。在“震源与台站”的俯视图选择添加台站或移动震源。\n\n'
            '运行和保存\n在“计算设置”检测环境，然后开始计算。运行目录包含输入、日志与输出。保存工程时可跨平台打开 .cgfd 文件。按 Ctrl+Shift+S 或 ⌘+Shift+S 另存为。\n\n'
            '输入采用网格索引，深度从地表向下计。波形与快照分别沿用原始时间轴。预览的颜色表示合成地形相对高低。')
    def discard(self):
        if not self.dirty:return True
        r=QMessageBox.question(self,'未保存的工程','先保存当前修改吗？',QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel)
        if r==QMessageBox.StandardButton.Save:return bool(self.save(form=True))
        return r==QMessageBox.StandardButton.Discard
    def new(self):
        if self.use_raw:
            if not self.discardraw():return
            self.studio.open_demo()
            self.studio.nav.setCurrentRow(0)
            self.rawtitle.setText('高级    /    新算例')
            self.rawdirty=False
            self.go(5)
            return
        if not self.discard():return
        self.lastfile=None
        self.populate(model.example())
        self.section.buttons.button(0).click()
        self.go(0)
    @wrap
    def open(self):
        path=QFileDialog.getOpenFileName(self,'打开工程或主参数文件','','CGFD3D (*.cgfd *.cgfdx *.json)')[0]
        if path and path.lower().endswith(('.json','.cgfdx')):return self.readraw(Path(path))
        if path and self.discard():
            p=model.load(path)
            self.populate(p)
            self.lastfile=None if Path(path).name=='project.cgfd' else path
            self.go(0)
    @wrap
    def save(self,asnew=False,form=False):
        if self.use_raw and not form:return self.saveraw()
        p=self.project()
        path=self.lastfile
        if not path or asnew:
            path=QFileDialog.getSaveFileName(self,'保存桌面工程','model.cgfd','CGFD3D (*.cgfd)')[0]
            if not path:return False
            if not path.lower().endswith('.cgfd'):path+='.cgfd'
        if (Path(path).parent/'case.json').exists() and Path(path).name=='project.cgfd':
            raise ValueError('请另选文件名，避免改写计算时的参数记录。')
        model.dump(path,p)
        self.dirty=False
        self.lastfile=path
        self.ind.setText('已保存')
        return True
    def closeEvent(self,e):
        if self.active():
            QMessageBox.information(self,'任务进行中','请等待当前任务结束，或在运行监控中先停止计算。')
            e.ignore()
        elif not self.discard() or not self.discardraw():e.ignore()
        else:e.accept()

def create():
    app=QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('CGFD3D Desk')
    app.setStyle('Fusion')
    app.cntranslator=QTranslator(app)
    app.cntranslator.load('qtbase_zh_CN',QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))
    app.installTranslator(app.cntranslator)
    light=app.style().standardPalette()
    light.setColor(QPalette.ColorRole.Base,QColor('white'))
    light.setColor(QPalette.ColorRole.Text,QColor('#17344b'))
    light.setColor(QPalette.ColorRole.Window,QColor('#f1f5f8'))
    light.setColor(QPalette.ColorRole.WindowText,QColor('#17344b'))
    light.setColor(QPalette.ColorRole.ButtonText,QColor('#17344b'))
    app.setPalette(light)
    if 'SimSun' not in QFontDatabase.families() and '宋体' in QFontDatabase.families():
        QFont.insertSubstitution('SimSun','宋体')
    for name in ['Times New Roman','SimSun']:
        if name not in QFontDatabase.families() and not (name=='SimSun' and '宋体' in QFontDatabase.families()):
            QMessageBox.warning(None,'需要字体',f'系统中尚未检测到 {name}。请安装该字体后重启。\nWindows 可在可选功能中添加简体中文补充字体。')
            return app,None
    font=QFont()
    font.setFamilies(['Times New Roman','SimSun'])
    font.setPixelSize(15)
    app.setFont(font)
    app.setStyleSheet(STYLE.replace('DESK_ARROW',(engine.ROOT/'down.svg').as_posix()))
    plots.fonts()
    return app,Desk()
def main():
    app,w=create()
    if w is None:return 1
    w.show()
    return app.exec()
