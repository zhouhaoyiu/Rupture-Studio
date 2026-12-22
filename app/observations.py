"""Create MAT inputs in the 2026 format, without changing any source file."""
import csv,io
from scipy.io import savemat
from charts import *
GPS=['纬度 / °','经度 / °','东 / m','北 / m','上 / m']
FORMATS={'file_static_gnss':GPS,'file_gps':GPS,
 'file_insar':['纬度 / °','经度 / °','视线位移 / m','东向系数','北向系数','上向系数','景号'],
 '_earth':['深度 / km','Vp / km/s','Vs / km/s','密度 / g/cm³'],
 'file_tele':['台站名','纬度 / °','经度 / °','震中距 / km','方位角 / °','走时 / s'],
 'file_sm':['台站名','纬度 / °','经度 / °']}
FORMATS['file_tele_SH']=FORMATS['file_tele']
def build(key,rows,wave=None,hz=1,before=0):
    if not rows:raise ValueError('请填写记录')
    n=len(rows);nc=len(FORMATS[key]);wf=key in ('file_tele','file_tele_SH','file_sm')
    if any(len(x)!=nc for x in rows):raise ValueError('每行需要 '+str(nc)+' 列')
    a=np.array([[float(v) if str(v).strip() else np.nan for v in row[int(wf):]] for row in rows])
    if key=='_earth':
        if n<2 or not np.isfinite(a).all() or np.any(np.diff(a[:,0])<0) or np.any(a[:,1:]<0):raise ValueError('地球模型需要从浅至深排列的有效参数')
        return dict(earth=a)
    if not np.isfinite(a[:,:2]).all() or np.any(abs(a[:,:2])>[90,180]):raise ValueError('纬度、经度有误')
    if key=='file_static_gnss':
        if np.isinf(a).any() or not np.isfinite(a[:,2:]).any():raise ValueError('缺测分量留空，至少提供一个有效分量')
        return dict(gps=a)
    if not np.isfinite(a).all():raise ValueError('存在缺失数据或无效数值')
    if key=='file_gps':return dict(gps=a)
    if key=='file_insar':
        scenes=a[:,6]
        if not np.allclose(np.linalg.norm(a[:,3:6],axis=1),1,atol=.01):raise ValueError('每行的三个视线方向系数组成一个单位向量')
        if np.any(np.diff(scenes)<0) or np.any(scenes<1) or np.any(scenes%1):raise ValueError('景号从 1 开始，按升序排列')
        ends=np.flatnonzero(np.r_[np.diff(scenes)!=0,True])+1
        return dict(insar=a[:,:6],nsar=ends[:,None].astype(float))
    names=np.array([str(v[0]).strip() for v in rows],dtype=object)
    if '' in names:raise ValueError('请填写台站名')
    count=3 if key=='file_sm' else 1
    if wave is None or wave.ndim!=2 or wave.shape[1]!=n*count or not np.isfinite(wave).all():raise ValueError('波形表应有 '+str(n*count)+' 列，逐行对应时间采样点')
    if hz<=0 or before<0 or before>=len(wave)/hz:raise ValueError('请检查采样率和到时前长度')
    out=dict(loca=a[:,:2],mm=names[:,None],srate=float(hz))
    if count==3:out['ob']=wave.reshape(len(wave),n,3).transpose(0,2,1)
    else:out.update(da=a[:,2:4],ts=a[:,4:5],ob=wave,leng=float(len(wave)/hz),leng_before=float(before))
    return out
class Editor(QDialog):
    def __init__(self,field):
        super().__init__(field)
        self.field=field;self.key=key=field.key;self.wave=None
        self.setWindowTitle('制作观测与模型文件 · 2026');self.resize(950,650)
        l=QVBoxLayout(self);l.setContentsMargins(18,18,18,18)
        l.addWidget(label('按表头顺序填写或导入无表头的 CSV 文件。新文件将另存并填回当前参数。','sub',True))
        if key.startswith('file_tele') or key=='file_sm':
            self.hz=QDoubleSpinBox();self.hz.setDecimals(5);self.hz.setRange(.00001,1e5);self.hz.setValue(1)
            self.before=QDoubleSpinBox();self.before.setRange(0,10000)
            opts=[btn('导入波形 CSV',self.loadwaves,'folder'),label('采样率 / Hz'),self.hz]
            if key!='file_sm':opts.extend([label('到时前长度 / s'),self.before])
            self.wlab=label('等待波形','green')
            l.addWidget(row(*opts,None,self.wlab))
            l.addWidget(label('每行一个采样时刻，无时间列。'+('按台站顺序，每站依次为东、北、上三列。' if key=='file_sm' else '每个台站一列，与下方台站顺序相同。')+' 更换波形后需要提供格林函数库并启用重算。','hint',True))
        else:
            l.addWidget(label({'file_insar':'按景号升序排列。软件将自动生成每景累计终止行号 nsar。','file_static_gnss':'缺测分量留空，软件写入 NaN。不要用 0 代替缺测。','file_gps':'GPS 三分量位移均需有效；缺测请改用静态 GNSS。','_earth':'深度从浅到深排列，需覆盖最深的子断层。'}[key],'hint'))
        self.tab=QTableWidget(5,len(FORMATS[key]));self.tab.setHorizontalHeaderLabels(FORMATS[key])
        self.tab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tab.setAlternatingRowColors(True)
        l.addWidget(self.tab)
        l.addWidget(row(btn('导入表格',self.loadcsv,'folder'),btn('粘贴表格',self.paste),btn('增加行',lambda:self.tab.insertRow(self.tab.rowCount()),'add'),btn('删除行',self.delete),None,btn('预览',self.preview,'result'),btn('另存为 MAT',self.save,'save','go')))
    @safe
    def loadwaves(self):
        path=QFileDialog.getOpenFileName(self,'打开波形 CSV','','CSV (*.csv)')[0]
        if path:
            self.wave=np.loadtxt(path,delimiter=',',ndmin=2,encoding='utf-8-sig')
            self.wlab.setText(' × '.join(map(str,self.wave.shape)))
    def delete(self):
        for i in sorted({x.row() for x in self.tab.selectedIndexes()},reverse=True):self.tab.removeRow(i)
    def fill(self,text):
        rows=[r for r in csv.reader(io.StringIO(text),delimiter='\t' if '\t' in text else ',') if any(r)]
        if not rows or any(len(r)!=self.tab.columnCount() for r in rows):raise ValueError('请核对表头列数')
        self.tab.setRowCount(len(rows));self.tab.setUpdatesEnabled(False)
        for i,r in enumerate(rows):
            for j,v in enumerate(r):self.tab.setItem(i,j,QTableWidgetItem(v))
        self.tab.setUpdatesEnabled(True)
    @safe
    def loadcsv(self):
        path=QFileDialog.getOpenFileName(self,'选择无表头的 CSV 文件','','CSV (*.csv *.txt)')[0]
        if path:self.fill(Path(path).read_text(encoding='utf-8-sig'))
    @safe
    def paste(self):self.fill(QApplication.clipboard().text())
    def payload(self):
        rows=[]
        for i in range(self.tab.rowCount()):
            r=[self.tab.item(i,j).text().strip() if self.tab.item(i,j) else '' for j in range(self.tab.columnCount())]
            if any(r):rows.append(r)
        return build(self.key,rows,self.wave,self.hz.value() if self.wave is not None else 1,self.before.value() if self.wave is not None else 0)
    @safe
    def preview(self):Inspect('检查新建的 MAT 数据',{k:np.asarray(v) for k,v in self.payload().items()},self).exec()
    @safe
    def save(self):
        values=self.payload()
        p=QFileDialog.getSaveFileName(self,'另存输入文件',self.key.strip('_')+'.mat','MAT (*.mat)')[0]
        if p:
            path=Path(p).with_suffix('.mat')
            if path.exists():raise ValueError('为保留原数据，请使用新的文件名')
            savemat(str(path),values,do_compression=True)
            self.field.set(str(path));self.accept()
