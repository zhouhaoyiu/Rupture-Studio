"""Chinese graphical editor. Dialogs and grids share a serializable draft."""
from pathlib import Path
import csv,json,os,tempfile
from PySide6.QtWidgets import (QWidget,QTableWidget,QTableWidgetItem,QAbstractItemView,QLineEdit,QComboBox,QFileDialog,QMessageBox,QHeaderView,QListWidget,QStackedWidget,QSizePolicy,QVBoxLayout,QCheckBox,QDialog,QDialogButtonBox,QFormLayout)
from PySide6.QtCore import Qt
from design import panel,row,scroll,label,btn
import assets,config,native,model
from assets import check,text
CHOICES={'坐标':{'0':'网格索引','1':'物理坐标'},'垂向':{'1':'向下深度','0':'向上坐标'},'子波':assets.WAVES}
for key in ('速度','应力','应变'):CHOICES[key]={'1':'保存','0':'关闭'}
def drop(items):
    w=QComboBox()
    for k,t in items.items():w.addItem(t,str(k))
    w.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
    w.setMinimumWidth(65)
    return w
def setdrop(w,value):
    n=w.findData(str(value))
    check(n>=0,'未识别的选项 '+str(value))
    w.setCurrentIndex(n)
def guard(fn):
    def call(self,*a):
        try:return fn(self,*a)
        except Exception as ex:QMessageBox.warning(self,'请检查',str(ex) or '文件内容不完整。')
    return call
class Sheet(QWidget):
    def __init__(self,title,changed):
        super().__init__()
        self.title=title
        self.changed=changed
        self.keys=[]
        l=QVBoxLayout(self)
        l.setContentsMargins(0,0,0,0)
        self.t=QTableWidget()
        self.t.setAlternatingRowColors(True)
        self.t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.t.setMinimumHeight(142)
        self.t.horizontalHeader().setStretchLastSection(True)
        self.t.verticalHeader().setDefaultSectionSize(34)
        self.t.cellDoubleClicked.connect(lambda i,j:self.edit(i))
        self.t.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed|QAbstractItemView.EditTrigger.AnyKeyPressed)
        self.t.itemChanged.connect(self.changed)
        l.addWidget(row(label(title,'green'),None,btn('新增',self.add,'add'),btn('编辑',lambda:self.edit(self.t.currentRow())),btn('删除',self.remove),btn('导入',self.loadcsv),btn('导出',self.savecsv),space=5))
        l.addWidget(self.t)
    def schema(self,keys,defaults):
        self.defaults=list(defaults)
        if self.keys==keys:return
        old=[dict(zip(self.keys,r)) for r in self.get()]
        self.keys=list(keys)
        self.t.setColumnCount(len(keys))
        self.t.setHorizontalHeaderLabels([self.caption(k) for k in keys])
        for j,k in enumerate(keys):self.t.setColumnWidth(j,max(85,len(self.caption(k))*16+25,140 if k in ('子波','子波参数','名称','坐标','垂向','起点 XYZ','步距 XYZ','点数 XYZ') else 0))
        self.put([[r.get(k,v) for k,v in zip(keys,defaults)] for r in old])
    def caption(self,k):
        return {'rho':'密度 ρ','vp':'纵波速度 Vp','vs':'横波速度 Vs','vp0':'纵向 Vp0','vs0':'纵向 Vs0','azimuth':'方位角','dip':'倾角','μ':'剪切模量 μ','D':'滑动量或速率 D','A':'面积 A','Fx':'力 Fx','Fy':'力 Fy','Fz':'力 Fz'}.get(k,k)
    def get(self):
        def val(i,j):
            w=self.t.cellWidget(i,j)
            return w.currentData() if w else self.t.item(i,j).text().strip()
        return [[val(i,j) for j in range(len(self.keys))] for i in range(self.t.rowCount())]
    def put(self,rows):
        for r in rows:
            check(len(r)==len(self.keys),self.title+'列数应为 '+str(len(self.keys)))
            for k,v in zip(self.keys,r):
                if k in CHOICES:check(str(v) in CHOICES[k],k+'选项不正确。')
        self.t.blockSignals(True)
        self.t.setRowCount(0)
        self.t.setRowCount(len(rows))
        for i,r in enumerate(rows):
            for j,(k,v) in enumerate(zip(self.keys,r)):
                if k in CHOICES:
                    w=drop(CHOICES[k]);setdrop(w,v)
                    w.currentIndexChanged.connect(self.changed)
                    self.t.setCellWidget(i,j,w)
                else:self.t.setItem(i,j,QTableWidgetItem(str(v)))
        self.t.blockSignals(False)
        self.changed()
    def add(self):
        self.edit(-1)
    def edit(self,i):
        d=QDialog(self)
        d.setWindowTitle(self.title+('   /   新增' if i<0 else f'   /   第 {i+1} 行'))
        d.resize(515,min(670,155+len(self.keys)*49))
        layout=QVBoxLayout(d)
        page=QWidget()
        form=QFormLayout(page)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        widgets=[]
        rows=self.get()
        for k,v in zip(self.keys,self.defaults if i<0 else rows[i]):
            if k in CHOICES:w=drop(CHOICES[k]);setdrop(w,v)
            else:w=QLineEdit(str(v))
            form.addRow(self.caption(k),w);widgets.append(w)
        layout.addWidget(scroll(page),1)
        layout.addWidget(row(None,btn('取消',d.reject),btn('确定',d.accept,'check','strong')))
        if d.exec():
            r=[w.currentData() if isinstance(w,QComboBox) else w.text().strip() for w in widgets]
            if i<0:i=len(rows);rows.append(r)
            else:rows[i]=r
            self.put(rows);self.t.selectRow(i)
    def remove(self):
        rows=sorted({i.row() for i in self.t.selectedIndexes()},reverse=True)
        for i in rows:self.t.removeRow(i)
        if rows:self.changed()
    @guard
    def loadcsv(self):
        path=QFileDialog.getOpenFileName(self,'按本表顺序导入 CSV，首行可用导出的表头','','CSV (*.csv)')[0]
        if path:
            with open(path,encoding='utf-8-sig',newline='') as f:rows=[r for r in csv.reader(f) if r]
            if rows and rows[0]==self.keys:rows.pop(0)
            check(len(rows)>0,'CSV 为空。')
            self.put(rows)
    @guard
    def savecsv(self):
        path=QFileDialog.getSaveFileName(self,'保存表格',self.title+'.csv','CSV (*.csv)')[0]
        if path:
            with open(path,'w',encoding='utf-8-sig',newline='') as f:
                csv.writer(f).writerows([self.keys]+self.get())

class Studio(QWidget):
    def __init__(self,owner,demo):
        super().__init__()
        self.owner=owner
        self.demo=demo
        self.busy=True
        self.fields={}
        self.tables={}
        self.when=[]
        self.orig={}
        self.embed={}
        self.base=demo
        l=QVBoxLayout(self)
        l.setContentsMargins(0,0,0,0)
        l.addWidget(row(btn('从基础模型载入',self.from_basic,'model'),btn('断层示例',self.example_fault,'source'),btn('打开算例',owner.pickraw,'folder'),btn('保存工程',owner.saveraw,'save'),None,btn('核对输入',owner.checkraw,'check','strong')))
        box,h=panel(False,'card',11,12)
        l.addWidget(box,1)
        self.nav=QListWidget()
        self.nav.setFixedWidth(150)
        self.nav.setStyleSheet('QListWidget{background:#f3f7f9;border:none;border-radius:9px;padding:5px;outline:0;} QListWidget::item{padding:11px 5px;border-radius:6px;color:#39556a;} QListWidget::item:selected{background:#d7eee9;color:#066762;font-weight:bold;}')
        h.addWidget(self.nav)
        self.stack=QStackedWidget()
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        h.addWidget(self.stack,1)
        self.info=label('','hint',True)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        l.addWidget(self.info)
        self.build()
        self.nav.setCurrentRow(0)
        self.refresh()
        self.defaults=self.values()
        self.open_demo()
    def page(self,title,sub):
        if self.nav.count():self.l.addStretch()
        self.nav.addItem(f'{self.nav.count()+1:02}    '+title)
        page,self.l=panel(True,'',(9,7,17,14),11)
        self.stack.addWidget(scroll(page))
        self.l.addWidget(label(sub,'sub'))
    def conditional(self,w,rule):
        if rule:self.when.append((w,rule))
        return w
    def hint(self,msg,rule=None,style='hint'):
        self.l.addWidget(self.conditional(label(msg,style,True),rule))
    def field(self,k,init='',opts=None):
        if isinstance(opts,dict):
            w=drop(opts)
            setdrop(w,init)
            w.currentIndexChanged.connect(self.changed)
        elif opts=='check':
            w=QCheckBox()
            w.setChecked(bool(int(init)))
            w.toggled.connect(self.changed)
        else:
            w=QLineEdit(str(init))
            w.setMinimumWidth(40)
            w.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            w.textChanged.connect(self.changed)
        w.setToolTip(k)
        self.fields[k]=w
        return w
    def line(self,*spec,show=None):
        boxes=[]
        for k,t,*args in spec:
            w=self.field(k,*args)
            box,b=panel(space=4)
            if isinstance(w,QCheckBox):w.setText(t)
            else:b.addWidget(label(t,'small'))
            if args and args[-1] in ('file','dir'):
                b.addWidget(row((w,1),btn('选择',lambda k=k,folder=args[-1]=='dir':self.choose(k,folder),'folder')))
            else:b.addWidget(w)
            boxes.append((box,1))
        self.l.addWidget(self.conditional(row(*boxes,space=11),show))
    def table(self,k,t,keys=None,default=None,show=None):
        sheet=Sheet(t,self.changed)
        self.tables[k]=sheet
        if keys:sheet.schema(keys,default)
        self.l.addWidget(self.conditional(sheet,show))
    def val(self,k):
        w=self.fields[k]
        if isinstance(w,QComboBox):return w.currentData()
        if isinstance(w,QCheckBox):return str(int(w.isChecked()))
        return w.text().strip()
    def set(self,k,v):
        w=self.fields[k]
        if isinstance(w,QComboBox):setdrop(w,v)
        elif isinstance(w,QCheckBox):w.setChecked(bool(int(v)))
        else:w.setText(str(v))
    def choose(self,k,folder):
        base=self.val('base')
        path=QFileDialog.getExistingDirectory(self,'选择目录',base) if folder else QFileDialog.getOpenFileName(self,'选择输入文件',base)[0]
        if path:self.set(k,Path(path).as_posix())
    def build(self):
        ln=self.line
        isval=lambda k,*v:lambda:self.val(k) in v
        self.page('计算设置','网格规模与模拟时间')
        self.hint('基础页和高级页分别保存。点“从基础模型载入”可复制当前地形、震源与台站。高级页运行使用此处的独立配置。')
        ln(('title','算例名称','山丘波场模拟'))
        ln(*[('n'+a,a.upper()+' 点数',80 if a!='z' else 60) for a in 'xyz'])
        ln(('px','X 向 MPI 进程',2),('py','Y 向 MPI 进程',2))
        ln(('clock','时间设置','steps',{'steps':'步长与步数','length':'步长与时长','auto':'自动估计步长'}),('t0','起始时刻 / s',0))
        ln(('dt','时间步长 / s',.008),show=isval('clock','length','steps'))
        ln(('steps','时间步数',250),show=isval('clock','steps'))
        ln(('length','计算时长 / s',2),show=isval('clock','length','auto'))
        ln(('check_stability','检查稳定性',1,'check'))
        ln(('base','相对输入路径的基准目录',str(self.demo),'dir'))
        self.page('网格与度量','空间坐标与曲线网格')
        ln(('grid','网格来源','layer_interp',{'cartesian':'直角坐标网格','layer_interp':'分层插值  ·  gdlay','import':'坐标分块  ·  NetCDF'}))
        ln(('origin','原点 XYZ / m','0 0 -5900'),('stepsize','间距 XYZ / m','100 100 100'),show=isval('grid','cartesian'))
        ln(('coordpath','坐标文件所在目录','','dir'),show=isval('grid','import'))
        gl=isval('grid','layer_interp')
        ln(('gdpath','分层网格文件','','file'),show=gl)
        ln(('refine','细化倍率 XYZ','1 1 1'),('start','水平起点 XY','3 3'),('vertical','垂向末层偏移',0),show=gl)
        self.hint('向量用空格分隔。垂向末层偏移决定顶部相对插值网格末端的位置。',gl)
        ln(('metric','网格度量','calculate',{'calculate':'根据网格计算','import':'读取度量分块'}))
        ln(('metricpath','度量文件所在目录','','dir'),show=isval('metric','import'))
        self.hint('导入 NetCDF 分块时，网格点数、并行划分和边界厚度应与原计算一致。')
        self.page('复杂介质','地下结构与各向异性')
        ln(('typ','传播介质','elastic_iso',{'elastic_iso':'各向同性弹性','elastic_vti':'垂直横向各向同性  VTI','elastic_aniso':'一般各向异性  /  TTI','viscoelastic_iso':'各向同性黏弹性','acoustic_iso':'声学  ·  上游未实现推进'}),('way','建模方式','code',{'code':'内置测试介质','table':'逐层填写参数','infile_layer':'三维层模型文件','infile_grid':'三维格点文件','import':'导入介质分块','binfile':'二进制参数体'}))
        self.hint('上游按介质类型选择测试模型，函数名仅留作记录。',isval('way','code'))
        ln(('code','测试函数名（上游保留字段）','md_gen_test_el_iso'),show=isval('way','code'))
        ln(('eq','网格点等效方法','loc',{'loc':'局部取值  loc','har':'调和平均  har','ari':'算术平均  ari','tti':'倾斜横向各向同性  tti'}),show=isval('way','table','infile_layer','infile_grid'))
        for k,t in [('infile_layer','层模型  /  md3lay'),('infile_grid','格点模型  /  md3grd'),('mdimport','介质分块所在目录')]:
            ln((k,t,'','dir' if k=='mdimport' else 'file'),show=isval('way','import' if k=='mdimport' else k))
        for k in ('Qp','Qs'):ln((k,k+' 单分量模型','','file'),show=lambda:self.val('typ')=='viscoelastic_iso' and self.val('way') in ('infile_layer','infile_grid'))
        tab=isval('way','table')
        ln(('recipe','层参数格式','elastic_isotropic',dict(zip(assets.PROPS,['各向同性  ·  密度与波速','VTI  ·  PREM','VTI  ·  Thomsen','VTI  ·  刚度','TTI  ·  Thomsen','TTI  ·  Bond','一般各向异性  ·  21 个刚度']))),show=tab)
        ln(('layout','5 × 5 水平采样网格  /  最小 X、最小 Y、间距 X、间距 Y（m）','-8000 -8000 8000 8000'),show=tab)
        self.table('layers','水平层',show=tab)
        self.hint('从高到低填写层顶高程，范围要覆盖计算域及外延点。密度 kg/m³，速度 m/s，刚度 Pa，角度为度。各参数可填单值或“基值 梯度 幂次”。起伏界面可直接选层模型文件。',tab)
        binary=isval('way','binfile')
        self.hint('文件按单精度存储。尺寸、间距和原点按文件维度排列。当前求解器只实现各向同性弹性及黏弹性二进制分支。',binary)
        ln(*[('bindim'+str(j+1),'维度 '+str(j+1),a,dict(x='X',y='Y',z='Z')) for j,a in enumerate('zxy')],show=binary)
        ln(('binsize','点数','60 80 80'),('binspacing','间距 / m','-100 100 100'),('binorigin','原点 / m','0 0 0'),show=binary)
        for k in config.BIN:
            if k in ('rho','Vp','Vs'):show=binary
            elif k in ('Qp','Qs'):show=lambda:binary() and self.val('typ')=='viscoelastic_iso'
            else:show=lambda:binary() and self.val('typ') in ('elastic_aniso','elastic_vti')
            ln(('bin'+k,k+' 文件','','file'),show=show)
        self.page('衰减参数','非弹性衰减')
        ln(('visco','衰减方法','off',{'off':'关闭','graves_Qs':'Graves  ·  Qs','gmb':'广义 Maxwell  ·  GMB'}))
        self.hint('GMB 与各向同性黏弹性介质配套。外部模型同时提供 Qp 和 Qs。Graves 使用内置弹性模型或有 Qs 的弹性分块。')
        ln(('Qs_freq','Qs 频率 / Hz',1),show=isval('visco','graves_Qs'))
        ln(('number_of_maxwell','Maxwell 数量',2),('min_freq','最低频率 / Hz',.1),('max_freq','最高频率 / Hz',10),('refer_freq','参考频率 / Hz',1),show=isval('visco','gmb'))
        self.page('边界条件','六面独立设置')
        self.hint('速度单位为 m/s。仅 CFS-PML 使用 α 和 β。顶部自由表面会生成峰值地震动，其他顶面条件不会生成。')
        self.l.addWidget(row(btn('五面指数吸收',lambda:self.boundaries('ablexp')),btn('五面 CFS-PML',lambda:self.boundaries('cfspml')),None,label('预设保留顶部自由面','hint')))
        for a,t in zip(config.FACES,config.FACE_NAMES):
            opts=dict(ablexp='指数吸收',cfspml='CFS-PML',off='不设吸收')
            if a=='z_top':opts['free']='自由表面'
            w=self.field(a,'free' if a=='z_top' else 'ablexp',opts)
            title=label(t,'green');title.setFixedWidth(78)
            arr=[title,(w,3)]
            for key,val,lab in [('number_of_layers',10,'层数'),('ref_vel',3000,'参考速度'),('alpha_max',3.14,'α 上限'),('beta_max',2,'β 上限')]:
                item=self.field(a+key,val)
                b,l=panel(space=3)
                l.addWidget(label(lab,'small'));l.addWidget(item)
                arr.append((b,2))
            self.l.addWidget(row(*arr))
        self.page('常规震源','点源、多点源与震源时间函数')
        ln(('srcmode','震源输入','file',{'file':'已有 .src 文件','analytic':'解析子波','series':'逐点时程','zero':'仅有限断层  ·  零振幅占位'}),('spatial','空间分布','gauss',{'gauss':'高斯展布','point':'单点注入'}))
        ln(('source_surface_force_is_strict','严格施加地表力',1,'check'))
        sf=isval('srcmode','file')
        ln(('srcpath','普通震源文件','','file'),show=sf)
        self.l.addWidget(self.conditional(row(btn('文件转为可编辑表格',self.convert_source),None),sf))
        ln(('event','事件名（用作输出文件名）','desk'),show=lambda:not sf())
        src=isval('srcmode','analytic','series')
        ln(('cmp','分量','1',{'1':'力','2':'矩张量','3':'力与矩张量'}),('mechanism','机制表示','0',{'0':'六分量直接输入','1':'走向、倾角、滑动角、μ、D、A'}),show=src)
        ln(('sc','位置','0',CHOICES['坐标']),('sz','第三坐标','1',CHOICES['垂向']),show=src)
        an=isval('srcmode','analytic')
        ln(('duration','解析时程长度 / s',1),show=an)
        self.table('analytic','解析源',show=an)
        self.hint('严格地表力的子波仅支持雷克、高斯、钟形。雷克填主频和延迟，高斯填宽度和延迟，钟形或刘氏填上升时间。克劳德填时移、起止频率和时长。阶跃、脉冲无需系数。',an)
        ser=isval('srcmode','series')
        ln(('sdt','源采样间隔 / s',.008),show=ser)
        self.table('series','源位置',['X','Y','Z','起始 / s'],[35,35,12,0],ser)
        self.table('samples','逐点时程',show=ser)
        self.hint('同一源的样点排在一起，各源点数相同。角度用度，μ 用 Pa，D 为逐点滑动速率，A 为 m²。',ser)
        self.hint('从有限断层页启用分布式源。程序要求 .src 至少有一个源，此处自动放置一个零力源。',isval('srcmode','zero'))
        self.page('有限断层','分布式震源与子断层破裂')
        ln(('dd','分布式源','off',{'off':'关闭','file':'导入分布式 NetCDF','table':'按子断层生成矩率'}))
        on=lambda:self.val('dd')!='off'
        self.l.addWidget(self.conditional(row(btn('仅用有限断层',lambda:self.set('srcmode','zero')),None),on))
        self.ddnote=label('','green',True);self.l.addWidget(self.ddnote)
        ln(('point','注入方式','1',{'1':'点注入','0':'平滑  ·  上游未实现'}),('batch','分批读取的时间步数',100),show=on)
        ln(('ddpath','NetCDF 分布式力或矩率','','file'),show=isval('dd','file'))
        dd=isval('dd','table')
        ln(('dc','位置','0',CHOICES['坐标']),('dz','第三坐标','1',CHOICES['垂向']),('dddt','采样间隔 / s',.008),show=dd)
        self.table('fault','子断层',['X','Y','Z','走向','倾角','滑动角','μ / Pa','滑动 / m','面积 / m²','延迟 / s','上升 / s'],[35,35,12,30,45,90,'6e9',.2,10000,0,.15],dd)
        self.hint('每行一个子断层中心。采用升余弦滑动速率，按 μ × 滑动量 × 面积归一化，角度为度，延迟相对计算起点。输出六分量矩率，X 东、Y 北、Z 向上。自定义时程请选 NetCDF。',dd)
        self.hint('现有分布式文件应含 time、x、y、z，三分量力或六分量矩率，数组顺序为 (number, time)。上游仅各向同性弹性及黏弹性分支调用分布式注入。')
        self.hint('设置顶部自由表面后，结果页还可看 PGA、PGV、PGD。')
        self.page('台站与测线','台站记录与规则测线')
        ln(('stmode','台站输入','file',{'file':'读取台站文件','table':'编辑台站表'}))
        st=isval('stmode','file')
        ln(('stationpath','台站文件','','file'),show=st)
        self.l.addWidget(self.conditional(row(btn('文件转为可编辑表格',self.convert_stations),None),st))
        self.table('stations','离散台站',['名称','坐标','垂向','X','Y','Z'],['S01',0,1,45,43,0],isval('stmode','table'))
        self.table('lines','接收测线',['名称','起点 XYZ','步距 XYZ','点数'],['line1','20 30 59','1 0 0',20])
        self.hint('测线位置用从 0 开始的全域索引，Z 从底向上。每个点的波形会出现在“台站波形”。')
        self.page('切片与快照','波场采样范围与记录分量')
        ln(*[('slice'+a,a.upper()+' 固定索引','') for a in 'xyz'])
        self.hint('每个方向可填多个索引，用空格分开，留空不输出。切片每个时间步保存，数据量可能较大。')
        self.table('snaps','波场快照',['名称','起点 XYZ','点数 XYZ','步距 XYZ','起始步','时间步距','速度','应力','应变'],['snap1','0 0 59','-1 -1 1','1 1 1',0,10,1,0,0])
        self.hint('双击行可逐项编辑。Z = 0 是底部。点数为采样后的点数，填 −1 时自动计算到区域末端。速度、应力和应变可多选。')
        self.page('输出与检查','输出文件与运行目录')
        ln(('is_export_grid','网格坐标',1,'check'),('is_export_media','介质参数',1,'check'),('is_export_metric','网格度量',1,'check'))
        ln(('output_all','逐步写出完整波场 w3d（占用空间很大）',0,'check'))
        self.hint('每次导出或运行创建独立目录。可填 output 下的子目录名。绝对路径、父目录和不兼容路径会安全归入 output 或 scratch。')
        for k,t in zip(config.FILES,['波形、峰值、切片和快照','网格与度量','介质分块','震源导出目录（上游保留）','有限断层临时文件']):
            ln((k,t,'./scratch' if k=='tmp_dir' else './output'))
        self.hint('以下参数可保存。上游源文件导出和 NaN 检查函数已注释，间断网格参数只被读取。',None,'warn')
        ln(('is_export_source','震源导出标志',0,'check'),('qc','NaN 日志步距',10))
        ln(('dis_grid_at_zindx','间断层 Z 索引',''),('dis_grid_factor','对应倍率',''))
        self.l.addStretch()
    def changed(self,*_):
        if self.busy:return
        if isinstance(self.sender(),QComboBox):
            self.busy=True
            try:
                if self.sender() is self.fields['typ']:
                    if self.val('typ')=='viscoelastic_iso':self.set('visco','gmb')
                    elif self.val('visco')=='gmb':self.set('visco','off')
                self.refresh()
            finally:self.busy=False
        if self.sender() is self.fields['title']:self.owner.rawtitle.setText('高级    /    '+self.val('title'))
        self.owner.rawchange()
    def refresh(self):
        for w,rule in self.when:w.setVisible(bool(rule()))
        for a in config.FACES:
            for k in ('number_of_layers','ref_vel','alpha_max','beta_max'):
                self.fields[a+k].setEnabled(self.val(a)=='cfspml' or self.val(a)=='ablexp' and k in ('number_of_layers','ref_vel'))
        self.ddnote.setText('未开启分布式源。' if self.val('dd')=='off' else '仅有限断层，普通源为零振幅。' if self.val('srcmode')=='zero' else '当前同时施加常规震源和分布式源。')
        comp=assets.source_fields(self.val('cmp'),self.val('mechanism'))
        defaults={'Fz':'1e10','Mxx':'1e14','Myy':'-1e14','μ':'6e9','D':.2,'A':10000,'走向':30,'倾角':45,'滑动角':90}
        self.tables['analytic'].schema(['X','Y','Z','起始 / s','子波','子波参数']+comp,[35,35,12,0,'ricker','2 0.5']+[defaults.get(k,0) for k in comp])
        self.tables['samples'].schema(comp,[0]*len(comp))
        props=assets.PROPS[self.val('recipe')].split()
        if self.val('typ')=='viscoelastic_iso' and self.val('recipe')=='elastic_isotropic':props+=['Qp','Qs']
        vals=dict(rho=2000,vp=3000,vs=1800,vp0=3000,vs0=1800,vph=3100,vpv=3000,vsh=1850,vsv=1800,eta=1,epsilon=.05,delta=.02,gamma=.03,azimuth=30,dip=45,Qp=200,Qs=100)
        for k in assets.CIJ:vals[k]=('18e9' if k[1]<'4' else '6.48e9') if k[1]==k[2] else '5.04e9' if k[2]<'4' else 0
        self.tables['layers'].schema(['层顶 Z / m']+props,[1000]+[vals[k] for k in props])
    def boundaries(self,k):
        for a in config.FACES:self.set(a,k if a!='z_top' else 'free')
    def values(self):
        return {**{k:self.val(k) for k in self.fields},**{k:v.get() for k,v in self.tables.items()}}
    def apply(self,d):
        self.busy=True
        try:
            for k,v in d.items():
                if k in self.fields:self.set(k,v)
            self.refresh()
            for k,table in self.tables.items():
                if k in d:table.put(d[k])
        finally:self.busy=False
    def payload(self):
        return dict(format='CGFD3D-Desk/2',form=self.values(),original=self.orig,embedded=self.embed)
    def project(self):
        d=self.values()
        p=config.compile_form(d,d['base'],self.orig,self.embed)
        p['project']=self.payload()
        return p
    @guard
    def convert_source(self):
        self.apply(assets.read_source(Path(self.val('base'))/self.val('srcpath')))
        self.changed()
    @guard
    def convert_stations(self):
        self.apply(dict(stmode='table',stations=assets.read_stations(Path(self.val('base'))/self.val('stationpath'))))
        self.changed()
    def load_dict(self,q,base,convert=False):
        d=config.original(q)
        d['base']=str(base)
        embed={}
        if convert:
            d.update(assets.read_source(base/d['srcpath']))
            d.update(stmode='table',stations=assets.read_stations(base/d['stationpath']))
            for field in ('gdpath','infile_layer'):
                if d.get(field):
                    k='@desk/'+Path(d[field]).name
                    embed[k]=(base/d[field]).read_text(encoding='utf8')
                    d[field]=k
            d['base']=str(Path.home())
        self.apply({**self.defaults,**d})
        self.orig=q
        self.embed=embed
    def example_fault(self):
        self.owner.readraw(self.demo/'finite'/'finite.cgfdx')
        if self.val('dd')=='table':self.nav.setCurrentRow(6)
    def open_demo(self):
        q=native.parse((self.demo/'case.json').read_text(encoding='utf8'))
        self.load_dict(q,self.demo,True)
        self.info.setText('已载入合成示例。选择左侧分类即可编辑，双击表格行可展开。')
    @guard
    def from_basic(self):
        if not self.owner.discardraw():return
        p=self.owner.project()
        with tempfile.TemporaryDirectory() as tmp:
            base=model.prepare(p,Path(tmp)/'converted')
            self.load_dict(native.parse((base/'case.json').read_text(encoding='utf8')),base,True)
        self.set('title',p['name'])
        self.owner.rawtitle.setText('高级    /    '+p['name'])
        self.changed()
        self.info.setText('已独立复制基础模型。修改网格尺寸后，请同步核对地形、坐标、切片与快照。')
    def read(self,path):
        q=native.parse(path.read_text(encoding='utf-8-sig'))
        if q.get('format')=='CGFD3D-Desk/2':
            d=q['form']
            if not d['base'] or not Path(d['base']).is_dir():d['base']=str(path.parent)
            self.apply({**self.defaults,**d})
            self.orig=q['original']
            self.embed=q['embedded']
        else:
            check('in_source_file' in q,'请选择 CGFD3D 主参数文件。')
            parent=path.parent
            if not (parent/q['in_source_file']).is_file() and (parent.parent/q['in_source_file']).is_file():parent=parent.parent
            self.load_dict(q,parent)
        self.info.setText('已载入 '+path.name+'。用“核对输入”检查引用文件和参数。')
        self.nav.setCurrentRow(0)
