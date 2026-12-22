"""SPGRN 2012 sequential REAL*4 records as read by IDS getg_wang_sub0."""
from pathlib import Path
import re,sys,math
import numpy as np
from PySide6.QtWidgets import QDialog,QSpinBox,QDoubleSpinBox,QVBoxLayout,QSlider,QFileDialog
from PySide6.QtCore import Qt
from design import row,label,btn
from charts import Canvas,safe,combo,jade
TRACES=['爆炸源 · 垂直','爆炸源 · 径向','走滑 · 垂直','走滑 · 径向','走滑 · 切向','倾滑 · 垂直','倾滑 · 径向','倾滑 · 切向','CLVD · 垂直','CLVD · 径向']
def bundled():
    for origin in [Path(sys.executable).absolute(),Path(__file__).absolute()]:
        for parent in list(origin.parents)[:6]:
            for name in ('IDS-offshore','outputs/IDS-offshore','work/rupture/gf/full'):
                root=parent/name/'green_func'
                if (root/'GreenInfo.dat').is_file() and (root/'grn_d99').is_file():return str(root)
    return ''
class Library:
    def __init__(self,root):
        self.directory=root=Path(root)
        p=root/'GreenInfo.dat'
        if not p.is_file():raise ValueError('请选择包含 GreenInfo.dat 的 green_func 目录。')
        lines=p.read_text(encoding='ascii',errors='replace').splitlines()
        if len(lines)<12 or 'REAL*4' not in ''.join(lines[:6]):raise ValueError('需要 IDS 的 SPGRN 单精度格式。')
        window,dt,n=map(float,lines[6].split()[:3]);self.nt=int(n);self.dt=dt
        if n<1 or dt<=0 or not math.isclose(window,dt*(n-1),abs_tol=.1):raise ValueError('时间窗与采样不匹配')
        count=int(lines[9])
        fields=[]
        for line in lines[10:]:
            if line.startswith('#'):break
            fields.extend(map(float,line.split()))
        if len(fields)!=count or not np.all(np.diff(fields)>0):raise ValueError('距离表长度或顺序不正确。')
        self.dist=np.array(fields)
        k=next((j+1 for j,s in enumerate(lines) if s.startswith('#   list of source_depths')),None)
        if k is None:raise ValueError('缺少震源深度表')
        nz=int(lines[k]);self.depths=[float(s.split()[0]) for s in lines[k+1:k+1+nz]]
        if len(self.depths)!=nz or nz<1 or not np.all(np.diff(self.depths)>0):raise ValueError('深度表不正确')
        # GreenInfo names are authoritative. Dense depth grids can share the
        # same rounded kilometre. Accept only simple local filenames.
        standard=['grn_d'+str(int(math.floor(z+.5))) for z in self.depths]
        seq=['grn_d'+str(i+1) for i in range(nz)]
        names=[s.split()[-1].strip(chr(39)+chr(34)).replace(chr(92),'/').split('/')[-1] for s in lines[k+1:k+1+nz]]
        if not any(s.startswith('grn_d') for s in names):names=standard
        if names not in (standard,seq) or len(set(names))!=nz:raise ValueError('格林函数文件名与深度不符，或多个深度指向同一文件。')
        self.indexed=names!=standard
        self.files=[root/name for name in names]
        self.words=3+10*(self.nt+2)
        bad=[f.name for f in self.files if not f.is_file() or f.stat().st_size!=4*self.words*count]
        if bad:raise ValueError('深度文件缺失或长度与 GreenInfo.dat 不符：'+'、'.join(bad[:6]))
        self.warning=''
        if self.indexed and (nz,count,self.nt)==(15,341,512):
            from hashlib import sha256
            if sha256(self.files[0].read_bytes()).hexdigest()=='c65bc56390016825ac77b29d0c7f0becb726c85f432b49dd27f60eacbf26edff':
                self.warning='旧会宁试算库第一层有约 1.91 万倍的数值跳变。请改选“会宁格林函数-双精度”中的 green_func。'
    def read(self,zindex,distance):
        index=int(np.argmin(abs(self.dist-distance)))
        a=np.fromfile(self.files[zindex],dtype='<f4',count=self.words,offset=4*self.words*index)
        b=a[3:].reshape(10,self.nt+2)
        if np.any(a.view('<i4')[[0,2]]!=4) or np.any(b.view('<i4')[:,[0,-1]]!=4*self.nt):raise ValueError('记录标记不匹配，检查字节序和数据类型。')
        if not np.all(np.isfinite(b[:,1:-1])) or not np.isfinite(a[1]):raise ValueError('记录含非有限值。')
        return self.dist[index],np.arange(self.nt)*self.dt+float(a[1]),b[:,1:-1]
class GreenView(QDialog):
    def __init__(self,folder,parent):
        super().__init__(parent);self.resize(1070,685);self.setWindowTitle('格林函数库 · IDS')
        lib=self.lib=Library(folder)
        l=QVBoxLayout(self);l.setContentsMargins(22,18,22,18)
        l.addWidget(label(lib.warning or '格林函数库   /   深度文件与记录长度检查通过','sub'))
        l.addWidget(label(f'{len(lib.depths)} 个深度层   ·   {len(lib.dist)} 个距离点   ·   10 个基本分量   ·   每道 {lib.nt} 点   ·   采样间隔 {lib.dt:g} s','green'))
        self.z=combo([f'{z:g} km' for z in lib.depths]);self.z.setCurrentIndex(int(np.argmin(abs(np.array(lib.depths)-43))))
        self.d=QDoubleSpinBox();self.d.setDecimals(3);self.d.setRange(lib.dist.min(),lib.dist.max());self.d.setValue(200)
        self.c=combo(TRACES);self.c.setCurrentIndex(2)
        self.msg=label('','hint')
        l.addWidget(row(label('震源深度'),self.z,label('距离 / km'),self.d,label('分量'),self.c,None,btn('保存图件',lambda:self.cv.save(),'save'),btn('导出十道',self.csv,'export')))
        self.cv=Canvas();l.addWidget(self.cv,1)
        self.slider=QSlider(Qt.Orientation.Horizontal);self.slider.setRange(0,len(lib.dist)-1)
        l.addWidget(row(label('距离点'),(self.slider,1),self.msg))
        self.slider.valueChanged.connect(lambda i:self.d.setValue(self.lib.dist[i]))
        self.d.valueChanged.connect(self.refresh);self.z.currentIndexChanged.connect(self.refresh);self.c.currentIndexChanged.connect(self.refresh)
        self.refresh()
    @safe
    def refresh(self,*a):
        d,t,series=self.lib.read(self.z.currentIndex(),self.d.value());self.t=t;self.x=series
        self.slider.blockSignals(True);self.slider.setValue(int(np.argmin(abs(self.lib.dist-d))));self.slider.blockSignals(False)
        self.msg.setText(f'最近采样点 {d:.3f} km   ·   起始时间 {t[0]:.3f} s')
        f=self.cv.figure;f.clear();a,b=f.subplots(2,1,sharex=True,height_ratios=[1.8,1])
        a.plot(t,series[self.c.currentIndex()],lw=1.05,c=jade)
        a.set_ylabel('速度格林函数（原库单位）');a.grid(alpha=.16)
        from plots import heat
        maximum=np.max(abs(series)) or 1
        b.imshow(series,aspect='auto',extent=[t[0]-.5*self.lib.dt,t[-1]+.5*self.lib.dt,10.5,.5],cmap=heat,vmin=-maximum,vmax=maximum,interpolation='nearest')
        b.set(xlabel='时间 / s',ylabel='原库分量序号')
        b.set_yticks([1,3,5,7,9]);self.cv.draw_idle()
    @safe
    def csv(self):
        path=QFileDialog.getSaveFileName(self,'保存当前深度和距离的全部分量','green.csv','CSV (*.csv)')[0]
        if path:np.savetxt(path,np.c_[self.t,self.x.T],delimiter=',',header='time_s,'+','.join(TRACES),comments='',encoding='utf-8-sig')

class Check43(QDialog):
    """Single-source-depth trial. Separate from the full 50-depth library."""
    def __init__(self,parent):
        from fields import ROOT
        super().__init__(parent);self.resize(1120,760);self.setWindowTitle('原版 EXE 与 Mac 原生程序  /  43 km 同参数试算')
        here=ROOT/'samples/check43'
        self.mac=Library(here/'mac/green_func');self.ref=Library(here/'exe/green_func')
        assert self.mac.depths==self.ref.depths==[43] and np.array_equal(self.mac.dist,self.ref.dist)
        assert self.mac.dt==self.ref.dt and self.mac.nt==self.ref.nt
        lib=self.ref
        def array(g):
            a=np.memmap(g.files[0],dtype='<f4',mode='r',shape=(len(g.dist),g.words))
            return a[:,1],a[:,3:].reshape(len(g.dist),10,g.nt+2)[:,:,1:-1]
        t,x=array(self.mac);u,y=array(lib)
        if not np.array_equal(t,u):raise ValueError('两次计算的起始时间不一致')
        power=np.empty(x.shape[:2]);delta=np.empty_like(power)
        for i in range(0,len(lib.dist),40):
            sub=slice(i,i+40)
            a=x[sub].astype(float);b=y[sub].astype(float)
            power[sub]=(b*b).sum(axis=2);delta[sub]=((a-b)**2).sum(axis=2)
        self.err=np.sqrt(np.divide(delta,power,where=power>0,out=np.full_like(power,np.nan)))*100
        self.worst=np.unravel_index(np.nanargmax(self.err),self.err.shape)
        box=QVBoxLayout(self);box.setContentsMargins(22,17,22,14)
        box.addWidget(row(label('43 km 单层试算   /   原版 EXE 与 Mac 原生程序','sub'),None,btn('导出当前道',self.csv,'export'),btn('保存图件',lambda:self.cv.save(),'save')))
        box.addWidget(label(f'以原版 EXE 为参考    ·    整层相对二范数差 {100*np.sqrt(delta.sum()/power.sum()):.3f}%    ·    {np.sum(power>0):,} 道非零记录的中位数 {np.nanmedian(self.err):.3f}%    ·    最大值 {np.nanmax(self.err):.3f}%','green'))
        self.slider=QSlider(Qt.Orientation.Horizontal);self.slider.setRange(0,len(lib.dist)-1)
        self.c=combo(TRACES);self.msg=label('','hint')
        box.addWidget(row(self.c,label('距离点'),(self.slider,1),self.msg,btn('定位最大差异',self.jump)))
        self.cv=Canvas();box.addWidget(self.cv,1)
        box.addWidget(label('点击色块查看两条波形。白色表示参考道全零。这里两次计算都只设了 43 km 一层，与正式 50 层库分开保存。','hint',True))
        self.jump();self.refresh()
        self.slider.valueChanged.connect(self.refresh);self.c.currentIndexChanged.connect(self.refresh)
        self.cv.mpl_connect('button_press_event',self.click)
    def setpair(self,i,j):
        self.c.blockSignals(True);self.c.setCurrentIndex(int(j));self.c.blockSignals(False)
        if self.slider.value()==int(i):self.refresh()
        else:self.slider.setValue(int(i))
    def jump(self):self.setpair(*self.worst)
    def click(self,event):
        if event.inaxes is self.map and event.xdata is not None and event.ydata is not None:
            self.setpair(int(np.argmin(abs(self.ref.dist-event.xdata))),np.clip(round(event.ydata)-1,0,9))
    def refresh(self,*args):
        i=self.slider.value();k=self.c.currentIndex();d=self.ref.dist[i]
        _,self.t,a=self.mac.read(0,d);_,_,b=self.ref.read(0,d);self.x=a[k].astype(float);self.y=b[k].astype(float)
        s='参考道全零' if np.isnan(self.err[i,k]) else f'相对差 {self.err[i,k]:.3f}%'
        self.msg.setText(f'{d:.3f} km    ·    {s}')
        f=self.cv.figure;f.clear()
        gs=f.add_gridspec(3,1,height_ratios=[1.6,.84,1.25])
        first=f.add_subplot(gs[0]);diff=f.add_subplot(gs[1],sharex=first);self.map=f.add_subplot(gs[2])
        first.plot(self.t,self.y,lw=1.5,color='#1c476b',label='原版 EXE')
        first.plot(self.t,self.x,lw=1.05,color='#e8733b',ls='--',label='Mac 原生')
        first.legend(loc='upper right',frameon=False,ncol=2);first.set_ylabel('速度格林函数');first.tick_params(labelbottom=False)
        diff.plot(self.t,self.x-self.y,color=jade,lw=.9);diff.set(ylabel='Mac 减 EXE',xlabel='时间 / s')
        for ax in [first,diff]:ax.margins(x=0,y=.13);ax.grid(alpha=.13)
        m=self.map.pcolormesh(self.ref.dist,np.arange(1,11),self.err.T,cmap='YlOrRd',vmin=0,shading='nearest',rasterized=True)
        self.map.set(xlabel='震中距 / km',ylabel='分量序号',yticks=[1,3,5,7,9],ylim=(10.5,.5))
        self.map.plot([d],[k+1],'o',mec='#16344a',mfc='none',ms=10,mew=1.6)
        f.colorbar(m,ax=self.map,label='相对差 / %',pad=.02,aspect=13)
        self.cv.draw_idle()
    @safe
    def csv(self):
        path=QFileDialog.getSaveFileName(self,'保存叠图数据',f'43km_{self.ref.dist[self.slider.value()]:g}km_c{self.c.currentIndex()+1}.csv','CSV (*.csv)')[0]
        if path:np.savetxt(path,np.c_[self.t,self.y,self.x,self.x-self.y],delimiter=',',header='time_s,exe,mac,mac_minus_exe',comments='')
