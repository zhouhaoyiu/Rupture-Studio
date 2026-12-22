"""Integrated SAC, MPI fields, grid, media and metrics viewer."""
from pathlib import Path
from collections import defaultdict
import re,json
import numpy as np
from PySide6.QtWidgets import QWidget,QCheckBox,QVBoxLayout,QComboBox,QSlider,QFileDialog,QMessageBox,QSizePolicy,QSpinBox
from PySide6.QtCore import Qt,QTimer
from design import row,label,btn,group
from plots import Trace,heat,sea
from results import read_sac
import native,planes,tiles

NAMES=['台站波形','波场快照','波场切片','峰值地震动','网格坐标','介质参数','网格度量']
HINT=['在台站与测线页添加记录点。','在快照页添加范围并选择保存分量。','在切片页填写 X、Y 或 Z 索引。','顶部设为自由表面才会生成峰值文件。','勾选导出网格坐标。','勾选导出介质参数。','勾选导出网格度量。']
UNITS=dict(x='坐标 X / m',y='坐标 Y / m',z='高程 Z / m',rho='密度 / kg/m³',mu='剪切模量 / Pa',Vp='纵波速度 / m/s',Vs='横波速度 / m/s',jac='雅可比行列式')
UNITS['lambda']='拉梅常数 λ / Pa'
def desc(k):
    if k in UNITS:return k+'  '+UNITS[k]
    if k.startswith('PG'):
        return k+'  '+dict(PGV='速度 / m/s',PGA='加速度 / m/s²',PGD='位移 / m').get(k[:3],'')
    return k+'  '+{'V':'速度 / m/s','T':'应力 / Pa','E':'应变','c':'刚度 / Pa'}.get(k[:1],'')
def switch(w,items,prefer=None):
    w.blockSignals(True)
    w.clear()
    for txt,k in items:w.addItem(txt,k)
    if prefer is not None and w.findData(prefer)>=0:w.setCurrentIndex(w.findData(prefer))
    w.blockSignals(False)
    if w.sizePolicy().horizontalPolicy()!=QSizePolicy.Policy.Ignored and items:
        w.setMinimumWidth(min(239,max(w.fontMetrics().horizontalAdvance(t) for t,k in items)+50))
def safe(fn):
    def call(self,*a):
        try:return fn(self,*a)
        except Exception as ex:
            self.pause()
            self.blank(str(ex))
    return call

class Gallery(QWidget):
    def __init__(self):
        super().__init__()
        self.timer=QTimer(self,interval=120)
        self.timer.timeout.connect(self.next)
        self.files=None
        self.export_data=None
        l=QVBoxLayout(self)
        l.setContentsMargins(0,0,0,0)
        self.tabs=group(NAMES)
        self.tabs.buttons.idClicked.connect(self.select)
        l.addWidget(row(self.tabs,None))
        self.sets,self.var,self.cut=[QComboBox() for _ in range(3)]
        self.level=QSpinBox()
        self.level.setStyleSheet('QSpinBox{padding:6px;min-width:66px;}')
        self.sets.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.sets.setMinimumWidth(100)
        self.sets.currentIndexChanged.connect(self.configure)
        self.var.currentIndexChanged.connect(self.component)
        self.cut.currentIndexChanged.connect(self.orient)
        self.level.valueChanged.connect(self.draw)
        self.csv=btn('导出 CSV',self.savecsv,'export')
        self.tools=row((self.sets,1),self.var,self.cut,self.level,self.csv)
        l.addWidget(self.tools)
        self.fig=Trace()
        self.fig.mpl_connect('scroll_event',self.zoom_mesh)
        self.fig.mpl_connect('button_press_event',self.reset_mesh)
        l.addWidget(self.fig,1)
        self.play=btn('播放',self.toggle,'play')
        self.slider=QSlider(Qt.Orientation.Horizontal)
        self.slider.valueChanged.connect(self.draw)
        self.frame=label('','green')
        self.hold=QCheckBox('锁定当前色标')
        self.last_range=None
        self.held=None
        self.hold.toggled.connect(self.toggle_range)
        self.controls=row(self.play,(self.slider,1),self.frame,self.hold)
        l.addWidget(self.controls)
        self.note=label('','hint',True)
        l.addWidget(self.note)
    def load(self,root,conf):
        self.pause()
        self.q=conf
        self.files=[defaultdict(dict) for _ in NAMES]
        self.coords={}
        self.debug=defaultdict(list)
        snaps=[a['name'] for a in conf.get('snapshot',[])]
        for f in sorted(root.rglob('*')):
            if f.suffix.lower()=='.sac':
                n,k=f.stem.rsplit('.',1)
                self.files[0][n][k]=f
            elif f.suffix.lower()=='.nc':
                m=re.fullmatch(r'w3d_\d+_\d+_it(\d+)\.nc',f.name)
                if m:
                    self.debug[int(m[1])].append(f)
                    continue
                n=tiles.stem(f)
                c=1 if n in snaps else {'PG_V_A_D':3,'coord':4,'media':5,'metric':6}.get(n,2 if n.startswith('slice') else None)
                if c is None:continue
                self.files[c].setdefault(n,[]).append(f)
                if c==4:
                    m=re.search(r'_px(\d+)_py(\d+)',f.name)
                    if m:self.coords[tuple(map(int,m.groups()))]=f
        if self.debug:self.files[1]['@w3d']=self.debug[min(self.debug)]
        for i,items in enumerate(self.files):
            self.tabs.buttons.button(i).setToolTip(f'{len(items)} 组' if items else HINT[i])
        self.select(next((i for i,v in enumerate(self.files) if v),0))
    def blank(self,msg):
        self.fig.figure.clear()
        self.fig.figure.text(.5,.5,'暂无可显示的数据',ha='center',color='#647c90',fontsize=14)
        self.fig.draw_idle()
        self.note.setText(msg)
        self.export_data=None
    def select(self,i):
        if self.files is None:return
        self.pause()
        self.tabs.buttons.button(i).setChecked(True)
        self.i=i
        data=self.files[i]
        self.tools.setVisible(bool(data))
        self.controls.hide()
        if not data:return self.blank('本次未发现'+NAMES[i]+'。'+HINT[i]+' 不会混入示例数据。')
        def title(n):
            if n=='@w3d':return '完整波场  /  每步 w3d'
            if i==2:return '固定 '+n[5].upper()+'  /  '+n[8:]
            if i==0:return n
            return NAMES[i]+'   /   '+n
        switch(self.sets,[(title(n),n) for n in data])
        self.configure()
    @safe
    def configure(self,*_):
        self.pause()
        i=self.i
        self.n=self.sets.currentData()
        self.paths=self.files[i][self.n]
        self.sets.setToolTip(self.n)
        self.clear_range()
        self.controls.hide()
        self.cut.hide()
        self.level.hide()
        if i==0:
            modes=[('三分量速度','all')] if all(k in self.paths for k in ('Vx','Vy','Vz')) else []
            switch(self.var,modes+[(desc(k),k) for k in self.paths])
            return self.draw()
        keys,shape=planes.meta(self.paths[0])
        self.size,self.snap=planes.geometry(self.q,self.n)
        self.time=len(self.debug) if self.n=='@w3d' else shape.get('time',0)
        modes=[(desc(k),k) for k in keys]
        if i==4 and all(k in keys for k in 'xyz'):modes=[('实际网格剖面','mesh'),('三维网格','mesh3')]+modes
        if i==5 and all(k in keys for k in ('rho','mu','lambda')):modes.extend([(desc(k)+'（换算）',k) for k in ['Vp','Vs']])
        switch(self.var,modes,{1:'Vz',2:'Vz',3:'PGA'}.get(i))
        self.controls.setVisible(self.time>0)
        self.slider.blockSignals(True)
        self.slider.setRange(0,max(0,self.time-1))
        self.slider.setValue(self.time//2)
        self.slider.blockSignals(False)
        self.volume=all(a in shape for a in 'ijk')
        if self.volume:
            switch(self.cut,[('水平 XY','k'),('垂直 XZ','j'),('垂直 YZ','i')],next((a for a in 'kji' if self.size[a]==1),'j' if i in (4,5) else 'k'))
            self.cut.setVisible(min(self.size.values())>1)
        self.orient()
    def toggle_range(self,on):
        self.held=self.last_range if on else None
        self.draw()
    def clear_range(self):
        self.hold.blockSignals(True)
        self.hold.setChecked(False)
        self.hold.blockSignals(False)
        self.last_range=self.held=None
    def component(self,*_):
        self.clear_range()
        self.draw()
    def orient(self,*_):
        self.clear_range()
        self.axis=self.cut.currentData() if self.volume else None
        num=self.size[self.axis] if self.axis else 1
        self.level.blockSignals(True)
        self.level.setPrefix((self.axis or '')+' = ')
        self.level.setRange(0,num-1)
        self.level.setValue(num//2)
        self.level.blockSignals(False)
        self.level.setVisible(num>1)
        self.draw()
    def read(self,k):
        return planes.plane(self.paths,self.q,k,self.axis,self.level.value(),self.slider.value(),self.coords)
    @safe
    def draw(self,*_):
        k=self.var.currentData()
        if not k:return
        self.export_data=None
        self.fig.setCursor(Qt.CursorShape.ArrowCursor)
        if self.i==0:
            keys=['Vx','Vy','Vz'] if k=='all' else [k]
            a=[read_sac(self.paths[c]) for c in keys]
            t=a[0][0]
            if any(not np.array_equal(t,u[0]) for u in a):raise ValueError('SAC 分量的时间轴不一致。')
            v=np.array([u[1] for u in a])
            if k=='all':self.fig.draw_wave(t,v,self.n)
            else:
                ax=self.fig.axis()
                self.fig.figure.subplots_adjust(left=.14,right=.96,top=.88,bottom=.14)
                ax.plot(t,v[0],lw=1,color='#0d8283')
                ax.set(xlabel='SAC 时间 / s',ylabel=desc(k),title=self.n+'    '+k,xlim=(t[0],t[-1]))
                ax.grid(ls=':',alpha=.35)
            self.export_data=np.column_stack([t,v.T]),'time_s,'+','.join(keys)
            self.note.setText(f'{len(t)} 个采样点    /    采样间隔 {t[1]-t[0]:.6g} s    /    沿用 SAC 文件时间，CSV 保留原始数值。')
            self.fig.draw_idle()
            return
        if self.n=='@w3d':
            self.debug_step=sorted(self.debug)[self.slider.value()]
            self.paths=self.debug[self.debug_step]
        if k=='mesh3':return self.mesh3()
        ax=self.fig.axis()
        self.fig.figure.subplots_adjust(left=.11,right=.94,bottom=.14,top=.87)
        if k=='mesh':
            axkey={'i':'yz','j':'xz','k':'xy'}[self.axis]
            x,axes,t=self.read(axkey[0])
            y=self.read(axkey[1])[0]
            for a,b in ((x,y),(x.T,y.T)):
                step=max(1,len(a)//48)
                sel=np.unique(np.r_[np.arange(0,len(a),step),len(a)-1])
                ax.plot(a[sel].T/1000,b[sel].T/1000,lw=.65,color='#14858c',alpha=.75)
            ax.set_aspect('equal',adjustable='box')
            ax.set(xlabel=axkey[0].upper()+' / km',ylabel=axkey[1].upper()+' / km',title='网格节点实际坐标   ·   等比例')
            self.export_data=np.column_stack((x.ravel(),y.ravel())),','.join(c+'_m' for c in axkey)
            shape=x.shape
            text='按坐标连线，密集网格抽线显示。CSV 导出此剖面全部节点坐标。'
        else:
            derived=k in ('Vp','Vs') and '换算' in self.var.currentText()
            data,axes,t=self.read('rho' if derived else k)
            if derived:
                mu=self.read('mu')[0]
                data=np.sqrt((mu if k=='Vs' else self.read('lambda')[0]+2*mu)/data)
                if not np.isfinite(data).all():raise ValueError('密度或弹性常数异常。')
            shape=data.shape
            wave=self.i in (1,2)
            lo,hi=data.min(),data.max()
            span=max(abs(lo),abs(hi),1.e-30)
            if wave:
                self.last_range=span
                span=self.held or span
            kw=dict(vmin=-span,vmax=span) if wave else {}
            # Use a square index grid, except for intentional subsampling in a snapshot.
            ratio=1.
            if self.snap:
                stride=dict(zip('ijk',self.snap['grid_index_incre']))
                ratio=stride[axes[0]]/stride[axes[1]]
            if min(shape)==1:ratio='auto'
            sm=ax.imshow(data,origin='lower',aspect=ratio,interpolation='nearest',cmap=heat if wave else 'viridis',**kw)
            bar=self.fig.figure.colorbar(sm,ax=ax,shrink=.91,pad=.035)
            if lo==hi:bar.set_ticks([lo])
            def axis(a):
                ix='ijk'.index(a)
                suffix='采样索引' if self.snap else '全域索引'
                return 'XYZ'[ix]+'  /  '+suffix
            ax.set(xlabel=axis(axes[1]),ylabel=axis(axes[0]))
            ax.set_title(('w3d    第 '+str(self.debug_step)+' 步' if self.n=='@w3d' else self.n)+'     '+desc(k)+(f'     {t:.5g} s' if t is not None else ''),fontsize=12,pad=12)
            self.export_data=data,''
            text=f'最小 {lo:.6g}    /    最大 {hi:.6g}'+(('    /    已锁定色标' if self.held else '    /    逐帧定标') if wave else '')+('    /    本层数值均匀' if lo==hi else '')
        self.fig.draw_idle()
        self.frame.setText(f'{self.slider.value()+1} / {self.time} 帧    {t:.5g} s' if t is not None else (f'第 {self.debug_step} 步' if self.n=='@w3d' else ''))
        self.note.setText(f'全域   {shape[1]} × {shape[0]}    /    {len(self.paths)} 个分块    /    '+text)
    def mesh3(self):
        from mpl_toolkits.mplot3d import Axes3D
        self.fig.setCursor(Qt.CursorShape.OpenHandCursor)
        fig=self.fig.figure
        fig.clear()
        ax=fig.add_subplot(projection='3d',proj_type='ortho')
        fig.subplots_adjust(left=.02,right=.98,top=.98,bottom=.09)
        xyz=np.asarray([self.read(c)[0] for c in 'xyz'])
        other=['i','j','k']
        other.remove(self.axis)
        # Draw three intersecting sections of real node coordinates. Only decimate the display.
        for cut,index,color in [(other[0],self.size[other[0]]//2,'#8db0c3'),(other[1],self.size[other[1]]-1,'#6997af'),(self.axis,self.level.value(),'#078074')]:
            points=xyz if cut==self.axis else np.asarray([planes.plane(self.paths,self.q,c,cut,index,0,self.coords)[0] for c in 'xyz'])
            stride=max(1,int(np.ceil(max(points.shape[1:])/36)))
            ax.plot_wireframe(*(points/1000),rstride=stride,cstride=stride,color=color,alpha=.86,linewidth=.56)
        ax.set(xlabel='X / km',ylabel='Y / km',zlabel='Z / km')
        ax.set_box_aspect([np.ptp(axis()) for axis in (ax.get_xlim,ax.get_ylim,ax.get_zlim)],zoom=1.04)
        ax.view_init(26,-56)
        ax.mouse_init(rotate_btn=1,pan_btn=3,zoom_btn=2)
        self.mesh_limits=[fn() for fn in (ax.get_xlim,ax.get_ylim,ax.get_zlim)]
        self.export_data=xyz.reshape(3,-1).T,'x_m,y_m,z_m'
        self.note.setText('实际坐标，三面抽线显示。绿色面可切换方向与层号，CSV 导出该面全部坐标。左拖旋转，右拖平移，滚轮缩放，双击复位。')
        self.fig.draw_idle()
    def zoom_mesh(self,e):
        if not e.inaxes or e.inaxes.name!='3d':return
        ax=e.inaxes
        for get,setter in [(ax.get_xlim,ax.set_xlim),(ax.get_ylim,ax.set_ylim),(ax.get_zlim,ax.set_zlim)]:
            a,b=get();r=(b-a)*.5*1.14**(-np.clip(e.step,-2,2))
            setter((a+b)/2-r,(a+b)/2+r)
        self.fig.draw_idle()
    def reset_mesh(self,e):
        if e.dblclick and e.inaxes and e.inaxes.name=='3d':self.draw()
    def pause(self):
        self.timer.stop()
        self.play.setText('播放')
    def toggle(self):
        if self.timer.isActive():return self.pause()
        if self.slider.value()==self.slider.maximum():self.slider.setValue(0)
        self.play.setText('暂停')
        self.timer.start()
    def next(self):
        if self.slider.value()==self.slider.maximum():self.pause()
        else:self.slider.setValue(self.slider.value()+1)
    def savecsv(self):
        self.pause()
        if self.export_data is None:return
        path=QFileDialog.getSaveFileName(self,'保存当前数据',self.n+'.csv','CSV (*.csv)')[0]
        if path:
            try:
                a,h=self.export_data
                np.savetxt(path,a,delimiter=',',header=h,comments='',fmt='%.12g')
            except Exception as ex:QMessageBox.warning(self,'导出失败',str(ex))
