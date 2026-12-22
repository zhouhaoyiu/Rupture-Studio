"""Replay a Huining workflow with the external fixed observation pack."""
from pathlib import Path
import csv,hashlib,json,tempfile
import numpy as np
from PySide6.QtWidgets import QDialog,QVBoxLayout,QComboBox,QFileDialog
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from netCDF4 import Dataset
from design import row,btn,label
from fields import ROOT
import hnforward,native
from charts import safe
GROUPS={'fit_HN':'反演 HN','outer_HN':'外部 HN','inner_EI':'内圈 EI','outer_EI':'外部 EI'}
def group(s):return s['group']+'_'+s['kind']
def ratio(a,b):return np.square(a-b).sum()/np.square(a).sum()
def draw(fig,obs,models,j,title):
    fig.clear()
    ax=fig.subplots(3,1,sharex=True)
    fig.subplots_adjust(left=.096,right=.98,top=.83,bottom=.125,hspace=.29)
    fig.text(.035,.943,title,fontsize=13,color='#142e46',weight='bold')
    t=np.arange(120)*.5
    for c,tag in enumerate(('东','北','上')):
        a=ax[c]
        k=c*144+j
        for (name,data),col,ls in zip([('实测',obs)]+models,('#122b43','#ce4814','#137c86','#7652aa'),('-','-','--',':')):
            a.plot(t,1000*data[:,k],lw=1.45 if ls!=':' else 2,label=name,color=col,ls=ls)
        v=max(abs(np.array(a.get_ylim())))
        a.set(xlim=(0,60),ylim=(-v,v))
        a.set_yticks([-v*.8,0,v*.8],labels=[f'{x:.2g}' for x in (-v*.8,0,v*.8)])
        a.set_ylabel(tag+' / mm')
        a.grid(True,color='#e3ebf1',lw=.68)
        a.tick_params(length=0,pad=5)
    ax[-1].set_xlabel('相对发震时间 / s')
    ax[0].legend(loc='lower left',bbox_to_anchor=(0,1),ncols=4,frameon=False,columnspacing=1.2,fontsize=10)
def checked(d,r,pack):
    d=Path(d)
    if d.name=='output':d=d.parent
    def require(ok,why):
        if not ok:raise ValueError(why)
    for name,sha in [('observed.npz','4cc32d626a3b310f89ead7f23662593d05a317310f9b23c04483e8e6fe7ef6ef'),
                     ('quality.csv','4eac3f75d6d788875f724a4666f22e66a0afca295b41e67c72d09d0e4bd7efd7')]:
        p=pack/name
        require(p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==sha,'会宁实测联动包缺失或版本不符。请使用随附的原始核对文件。')
    with (pack/'quality.csv').open(encoding='utf-8-sig') as f:stations=list(csv.DictReader(f))
    with np.load(pack/'observed.npz',allow_pickle=False) as data:
        obs=data['obs']
        require(data['names'].tolist()==[a['station'] for a in stations],'实测记录顺序不符。')
    if (d/'run.json').exists():
        require(json.loads((d/'run.json').read_text(encoding='utf8'))['status']=='done','计算未正常完成。')
    q=native.parse((d/'case.json').read_text(encoding='utf-8-sig'))
    grid=q['grid_generation_method']['cartesian']
    h=grid['inteval'][0]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        hnforward.project(r,root,hnforward.receiver_file(pack),h)
        ref=json.loads((root/'case.json').read_text())
        for key in ('grid_generation_method','time_start','size_of_time_step','number_of_time_steps','ddsource_add_at_point',*['number_of_total_grid_points_'+c for c in 'xyz']):
            require(q.get(key,0)==ref[key],'请核对会宁网格和时间设置。')
        for key in ('in_station_file','in_source_file'):
            require(list(native.lines(d/q[key]))==list(native.lines(root/ref[key])),'台站或事件文件不符，请选择当前节面导出的会宁计算目录。')
        with Dataset(d/q['in_ddsource_file']) as a,Dataset(root/ref['in_ddsource_file']) as b:
            require(all(np.array_equal(a[k][:],b[k][:]) for k in ('time','x','y','z')) and
                    all(np.allclose(a[k][:],b[k][:],rtol=1.e-5,atol=0) for k in hnforward.RATE),
                    '正演震源和当前反演结果不一致。请核对节面、反演方式和输出目录。')
        with (root/'receiver.csv').open(encoding='utf-8-sig') as f:
            require([a['station'] for a in csv.DictReader(f)]==[a['station'] for a in stations],'台站顺序不一致。')
    from hnspectrum import correct
    syn=correct(hnforward.from_sac(d,stations),stations,r)
    require(np.isfinite(syn).all() and np.all(np.sum(syn**2,0)>0),'正演记录缺失、空白或异常。')
    return stations,obs,syn,h
class Review(QDialog):
    def __init__(self,parent,d,r,pack):
        super().__init__(parent)
        self.sta,self.obs,self.syn,h=checked(d,r,pack)
        self.physical=str(r.get("physicalMode",""))=="sh30"
        self.title=f"会宁  ·  节面 {int(r['plane'])}   /   {h:g} m"
        self.setWindowTitle('会宁实测检验   ·   '+str(d))
        self.resize(1060,760)
        box=QVBoxLayout(self);box.setContentsMargins(22,18,22,18)
        self.g=QComboBox();self.g.addItems(GROUPS.values())
        self.station=QComboBox();self.g.currentIndexChanged.connect(self.fill)
        self.station.currentIndexChanged.connect(self.updateplot)
        box.addWidget(row(label('台站组'),self.g,(self.station,1),btn('上一站',lambda:self.step(-1)),btn('下一站',lambda:self.step(1)),btn('导出逐站误差',self.export,'export')))
        self.note=label('','green',True);box.addWidget(self.note)
        self.cv=FigureCanvasQTAgg(Figure(figsize=(10,5.4)));box.addWidget(self.cv,1)
        box.addWidget(label('0.08–0.45 Hz 位移  ·  60 s  ·  误差为残差平方和与实测平方和之比。100% 相当于全零预测。震前对比偏低时请检查信号质量。仅适用于配套求解器的时间约定。','hint',True))
        self.fill()
    def fill(self):
        self.station.blockSignals(True);self.station.clear()
        for j,s in enumerate(self.sta):
            if group(s)==list(GROUPS)[self.g.currentIndex()]:self.station.addItem(s['station'],j)
        self.station.blockSignals(False);self.updateplot()
    def step(self,k):self.station.setCurrentIndex((self.station.currentIndex()+k)%self.station.count())
    def updateplot(self):
        j=self.station.currentData();s=self.sta[j];g=group(s)
        idx=np.tile([group(v)==g for v in self.sta],3)
        q=float(s['event_pre'])
        self.note.setText(f"本组 {self.station.count()} 站误差 {ratio(self.obs[:,idx],self.syn[:,idx]):.2%}    ·    本站误差 {ratio(self.obs[:,j::144],self.syn[:,j::144]):.2%}    ·    事件段 / 震前振幅 {q:.2f} 倍"+('    信号偏弱' if q<2 else ''))
        draw(self.cv.figure,self.obs,[('正演 + 浅层响应' if self.physical else '本次正演',self.syn)],j,self.title+'   /   '+s['station'])
        self.cv.draw_idle()
    @safe
    def export(self):
        p=QFileDialog.getSaveFileName(self,'导出逐站误差','会宁实测检验.csv','CSV (*.csv)')[0]
        if not p:return
        with open(p,'w',encoding='utf-8-sig',newline='') as f:
            out=csv.writer(f);out.writerow(['模型','台站','组别','误差比','事件段与震前振幅比','组内实测平方和占比','计算目录'])
            for j,s in enumerate(self.sta):
                out.writerow([self.title,s['station'],GROUPS[group(s)],ratio(self.obs[:,j::144],self.syn[:,j::144]),s['event_pre'],s['energy_fraction'],self.windowTitle()])
