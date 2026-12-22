from dataio import *
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt,QTimer,QAbstractTableModel,QModelIndex
from PySide6.QtGui import QDesktopServices
from design import panel,row,label,btn,group
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.colors import LinearSegmentedColormap,Normalize
from faultview import FaultView
from plots import heat,ink
from matplotlib import colormaps
from scipy.io import whosmat
from functools import wraps

sea=LinearSegmentedColormap.from_list('slip',['#eef5f7','#afdbda','#44b8ad','#087d83','#194e70','#142849'])
hot=LinearSegmentedColormap.from_list('depth',['#142f4b','#146b83','#23b6ac','#f4e284','#f78149','#af2849'])
jade='#068b83'
orange='#df643e'
def safe(fn):
    @wraps(fn)
    def call(self,*args):
        try:return fn(self,*args)
        except Exception as e:QMessageBox.warning(self,'请检查',str(e))
    return call
def combo(items):
    c=QComboBox();c.addItems(items);return c
def reset(c,items):
    c.blockSignals(True);c.clear();c.addItems(items);c.blockSignals(False)
def has(r,k):return k in r and r[k].size>0
def number(r,k,p=2):
    if not has(r,k) or not np.isfinite(vec(r[k])[0]):return '—'
    return f'{float(vec(r[k])[0]):.{p}f}'
class Canvas(FigureCanvasQTAgg):
    def __init__(self):
        super().__init__(Figure(figsize=(7,4),layout='constrained'))
        self.setMinimumSize(200,150);self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        self.fault_view=None
        self.mpl_connect('scroll_event',self.zoom)
    def zoom(self,e):
        if self.fault_view is not None:return self.fault_view.scroll(e)
        ax=e.inaxes
        if ax is None or ax.get_label()=='<colorbar>':return
        for t in ('x','y','z') if hasattr(ax,'get_zlim') else ('x','y'):
            a,b=getattr(ax,'get_'+t+'lim')()
            c=(a+b)/2 if hasattr(ax,'get_zlim') else getattr(e,t+'data')
            if c is None:return
            f=.84 if e.step>0 else 1/.84
            getattr(ax,'set_'+t+'lim')(c+(a-c)*f,c+(b-c)*f)
        self.draw_idle()
    @safe
    def save(self):
        name=QFileDialog.getSaveFileName(self,'保存图件','result.png','PNG (*.png);;PDF (*.pdf);;SVG (*.svg)')[0]
        if name:self.figure.savefig(name,dpi=300,bbox_inches='tight')
class ArrayTable(QAbstractTableModel):
    def __init__(self,a):
        super().__init__();self.a=a
    def rowCount(self,parent=QModelIndex()):return self.a.shape[0]
    def columnCount(self,parent=QModelIndex()):return self.a.shape[1]
    def data(self,index,role):
        if role==Qt.ItemDataRole.DisplayRole:
            val=self.a[index.row(),index.column()]
            return f'{val:.9g}' if isinstance(val,(float,np.floating)) else str(val)[:512]
    def headerData(self,n,o,role):
        if role==Qt.ItemDataRole.DisplayRole:return str(n+1)
class Inspect(QDialog):
    def __init__(self,title,fields,parent=None):
        super().__init__(parent);self.setWindowTitle(title);self.resize(1020,690)
        self.data=fields;self.file=None
        if isinstance(fields,Path):
            self.file=fields;self.data={}
            if fields.suffix.lower()=='.mat':
                try:self.data={k:None for k,shape,t in whosmat(fields)}
                except TypeError:self.data=readmat(fields)
            else:self.data=readfile(fields)
        self.names=list(self.data)
        self.key=combo(self.names);self.key.setMaximumWidth(385);self.meta=label('','hint')
        self.explain=label('','green',True)
        self.slice=QSpinBox();self.slice.setPrefix('切片  ')
        layout=QVBoxLayout(self)
        layout.addWidget(row(self.key,self.slice,self.meta,None,btn('导出当前表',self.export,'export'),btn('保存图件',lambda:self.cv.save(),'save')))
        layout.addWidget(self.explain)
        self.cv=Canvas();self.table=QTableView();self.table.setAlternatingRowColors(True)
        split=QSplitter(Qt.Orientation.Vertical);split.addWidget(self.cv);split.addWidget(self.table);split.setSizes([370,260]);layout.addWidget(split)
        self.key.currentIndexChanged.connect(self.select);self.slice.valueChanged.connect(self.plot)
        self.select()
    @safe
    def select(self,*args):
        if self.key.currentIndex()<0:return
        k=self.key.currentText()
        self.explain.setText(FIELDINFO.get(k,('静态 GNSS 数据筛选与分量信息' if k.startswith('static_gnss_info.') else '原程序字段')+'   ·   '+k))
        if self.data[k] is None:
            vals=readmat(self.file,[k])
            if k not in vals:
                for name,v in vals.items():
                    if name not in self.data:self.key.addItem(name)
                    self.data[name]=v
                self.data[k]=np.asarray(['结构体 · 请选择下拉列表中的子字段'])
            else:self.data[k]=vals[k]
        a=self.data[k];self.full=a
        self.meta.setText(' × '.join(map(str,a.shape))+'   '+str(a.dtype))
        self.slice.blockSignals(True);self.slice.setRange(1,max(1,math.prod(a.shape[2:])));self.slice.setValue(1);self.slice.setVisible(a.ndim>2);self.slice.blockSignals(False)
        self.plot()
    def plot(self,*args):
        a=self.full
        self.a=a=a.reshape(a.shape[:2]+(-1,),order='F')[:,:,self.slice.value()-1] if a.ndim>2 and a.size else view2(a)
        self.model=ArrayTable(a);self.table.setModel(self.model)
        fig=self.cv.figure;fig.clear();ax=fig.subplots()
        if a.size==0 or a.dtype.kind not in 'fiucb' or a.size==1:
            ax.set_axis_off();ax.text(.5,.5,'此分支没有返回该字段' if not a.size else str(a.flat[0])[:120],ha='center',transform=ax.transAxes)
        elif a.shape[1]<=6:
            sub=max(1,len(a)//50000);ax.plot(np.arange(1,len(a)+1,sub),a[::sub].real,lw=1.2);ax.set_xlabel('行号')
        else:
            img=ax.imshow(a[::max(1,len(a)//1600),::max(1,a.shape[1]//2000)].real,aspect='auto',cmap='viridis',extent=(.5,a.shape[1]+.5,len(a)+.5,.5))
            fig.colorbar(img,ax=ax);ax.set(xlabel='列号',ylabel='行号')
        self.cv.draw_idle()
    @safe
    def export(self):
        path=QFileDialog.getSaveFileName(self,'导出表格','matrix.csv','CSV (*.csv)')[0]
        if path:
            import csv
            with open(path,'w',encoding='utf-8-sig',newline='') as f:csv.writer(f).writerows(self.a)
class Viewer(QWidget):
    def __init__(self):
        super().__init__()
        self.r={};self.clock=QTimer(self,interval=145);self.clock.timeout.connect(self.advance)
        self.layout=QVBoxLayout(self);self.layout.setContentsMargins(0,0,0,0);self.layout.setSpacing(13)
        self.info=label('','green')
        self.layout.addWidget(row((self.info,1),btn('全部字段与表格',self.inspect,'result'),btn('保存图件',lambda:self.cv.save(),'save')))
        self.nums=[];self.caps=[];stats=[]
        for i in range(4):
            card,l=panel(True,'card',(16,11,12,10),3);t=label('','small');v=label('','num');l.addWidget(t);l.addWidget(v);self.nums.append(v);self.caps.append(t);stats.append((card,1))
        self.stats=row(*stats,space=12);self.layout.addWidget(self.stats)
        card,l=panel(True,'card',13,7);self.layout.addWidget(card,1)
        self.tabs=combo([]);self.tabs.setMinimumWidth(148);self.pick=combo([]);self.spin=QSpinBox();self.spin.setPrefix('道号  ');self.spin.setMinimum(1)
        self.hint=label('','hint');self.hint.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
        self.preset=combo(['斜视','俯视','正视','侧视','正对断层'])
        self.tabs.currentIndexChanged.connect(self.tab);self.pick.currentIndexChanged.connect(self.type)
        self.spin.valueChanged.connect(self.paint);self.preset.currentIndexChanged.connect(self.paint)
        l.addWidget(row(self.tabs,self.pick,self.spin,self.preset,(self.hint,1),btn('复位',self.paint,'redo')))
        self.cv=Canvas();l.addWidget(self.cv,1)
        self.pos=QSlider(Qt.Orientation.Horizontal);self.pos.valueChanged.connect(self.paint)
        self.play=btn('播放',self.toggle,'play');self.time=label('','green')
        self.ctrl=row(self.play,(self.pos,1),self.time);l.addWidget(self.ctrl)
    def inspect(self):Inspect('输出变量 · 保留原程序字段名',self.r,self).exec()
    def toggle(self):
        if self.clock.isActive():self.stop()
        else:
            if self.pos.value()==self.pos.maximum():self.pos.setValue(0)
            self.clock.start();self.play.setText('暂停')
    def stop(self):self.clock.stop();self.play.setText('播放')
    def advance(self):
        if self.pos.value()==self.pos.maximum():self.stop()
        else:self.pos.setValue(self.pos.value()+1)
    def load(self,r,title):
        self.stop();self.r=r;self.info.setText(title)
        self.info.setToolTip(title);self.info.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.dt=1/float(r.get('srate',1))
        self.series=None;self.warning=''
        if has(r,'idsMomentRate') or (has(r,'stf') and has(r,'varAngle') and has(r,'faultIndex')):
            try:self.series=history(r)[0]
            except ValueError as exc:self.warning=str(exc)
        self.waves=[(name,k,k2) for name,k,k2 in [('远震 P 波','ob_tele','syn_tele'),('远震 SH 波','ob_tele_SH','syn_tele_SH'),('强震动','obsm','synsm'),('W 相','ob_wphase','syn_wphase'),('全部波形','ob','syn')] if has(r,k) and has(r,k2) and r[k].size==r[k2].size]
        self.strains=[k for k in r if k.endswith(('.csv','.npy'))]
        tabs=[]
        if str(r.get('tag',''))=='front' and has(r,'holdout') and has(r,'ob') and r['holdout'].shape==r['ob'].shape:
            self.waves=[('20 站拟合','ob','syn'),('五折留出预测','ob','holdout')]
            if all(has(r,k) for k in ('siteParams','rock','crossH','obH')):
                self.waves[0]=('20 站拟合 · 含本站响应','ob','syn')
                self.waves.extend([('同一震源 · 无本站响应','ob','rock'),('用另一水平分量预测','obH','crossH')])
        if has(r,'slip'):
            tabs+=['滑移分布']
            if has(r,'faultCenter'):tabs+=['三维断层','地表投影']
            if has(r,'stf'):tabs+=['震源时间函数']
            if self.series is not None:tabs+=['子断层时程']
        if self.waves:tabs+=['波形拟合']
        if any(has(r,k) for k in ['locat','locat_sh','locasm','loca_static_gnss']):tabs+=['台站分布']
        if has(r,'slipsar') and has(r,'synsar') and has(r,'locasar'):tabs+=['InSAR 形变']
        if has(r,'obs_static_gnss'):tabs+=['GNSS 位移']
        if has(r,'slipg') and has(r,'syng') and has(r,'locagps'):tabs+=['GPS 位移']
        if has(r,'rsq'):tabs+=['迭代与误差']
        if self.strains:tabs+=['应力变化']
        items=[('矩震级   Mw',number(r,'mw')),('最大滑移量',f"{np.nanmax(r['slip']):.2f} m" if has(r,'slip') else '—'),('子断层总数',str(r.get('slip',np.array([])).size)),('波形归一化残差平方和',number(r,'misfitAll',4)) if has(r,'stf') else ('静态 GNSS 归一化残差平方和',number(r,'misfit_static_gnss',5))]
        if str(r.get('tag',''))=='front' and has(r,'cvRatio'):
            items[2:]=[('含本站响应的残差比' if has(r,'siteParams') else '拟合残差比',f"{float(r['misfitAll']):.2%}"),('留出预测残差比',f"{float(r['cvRatio']):.2%}")]
        for i,(title,val) in enumerate(items):self.nums[i].setText(val);self.caps[i].setText(title)
        self.stats.setVisible(has(r,'slip'))
        reset(self.tabs,tabs or ['结果概览'])
        end=max(0,r.get('stf',np.array([])).size-1)
        if has(r,'idsMomentRate') and np.any(r['idsMomentRate']):end=int(np.flatnonzero(r['idsMomentRate'])[-1])
        self.pos.blockSignals(True);self.pos.setRange(0,end);self.pos.setValue(self.pos.maximum());self.pos.blockSignals(False)
        self.tab()
    def tab(self,*args):
        self.stop();name=self.tabs.currentText();r=self.r
        items=[]
        if name=='滑移分布':
            self.slipkeys=[(n,k) for n,k in [('合滑移','slip'),('沿走向','slipx'),('沿上倾方向','slipy'),('东向投影','slipe'),('北向投影','slipn')] if has(r,k)]
            items=[n for n,k in self.slipkeys]
        if name=='子断层时程':items=['第 '+str(i+1)+' 段' for i in range(len(np.atleast_2d(r['grid_RowCol'])))]
        if name=='波形拟合':items=[n for n,_,_ in self.waves]
        if name=='台站分布':
            self.loc=[(txt,k) for txt,k in [('远震 P 波','locat'),('远震 SH 波','locat_sh'),('强震动','locasm'),('静态 GNSS','loca_static_gnss'),('GPS','locagps'),('W 相','locaw')] if has(r,k)]
            items=[txt for txt,k in self.loc]
        if name=='GPS 位移':items=['东分量','北分量','上分量'][:int(r['slipg'].size/np.atleast_2d(r['locagps']).shape[0])]
        if name=='GNSS 位移':items=['全部有效分量']+[f'{x} 分量' for x in 'ENU']
        if name=='InSAR 形变':
            edges=vec(r.get('nsar',[])).astype(int)
            if edges.size and edges.sum()==r['slipsar'].size:edges=edges.cumsum()
            self.edges=np.r_[0,edges]
            if edges.size and edges[-1]==r['slipsar'].size:items=['全部数据']+['第 '+str(i+1)+' 景' for i in range(len(edges))]
        if name=='应力变化':items=self.strains
        reset(self.pick,items)
        self.pick.setVisible(bool(items));self.pick.setMinimumWidth(192 if name=='波形拟合' and has(r,'siteParams') else 0);self.pick.setMaximumWidth(320);self.preset.setVisible(name=='三维断层')
        self.type()
    def type(self,*args):
        self.stop();name=self.tabs.currentText()
        self.ctrl.setVisible(self.series is not None and (name=='三维断层' or name=='滑移分布' and self.pick.currentIndex()==0))
        self.spin.setVisible(name in ['波形拟合','应力变化','子断层时程'])
        if name=='子断层时程':
            self.spin.blockSignals(True);self.spin.setRange(1,int(np.prod(np.atleast_2d(self.r['grid_RowCol'])[self.pick.currentIndex()])));self.spin.setValue(1);self.spin.setPrefix('段内序号  ');self.spin.blockSignals(False)
        if name in ['波形拟合','应力变化']:
            v=self.r[self.waves[self.pick.currentIndex()][1]] if self.waves else self.r[self.pick.currentText()]
            ch=self.spin.value() if self.waves and has(self.r,'siteParams') else 1
            if ch>view2(v).shape[1]:ch=(ch-1)%self.r['mm'].size+1
            self.spin.blockSignals(True);self.spin.setRange(1,view2(v).shape[1]);self.spin.setValue(ch);self.spin.setPrefix('道号  ' if self.waves else '列  ');self.spin.blockSignals(False)
        self.paint()
    def empty(self,fig,msg):
        ax=fig.subplots();ax.axis('off');ax.text(.5,.5,msg,transform=ax.transAxes,ha='center',va='center',color=ink,wrap=True)
    def paint(self,*args):
        fig=self.cv.figure
        camera=self.cv.fault_view
        if camera is not None:
            if self.sender() is self.pos and self.series is not None and self.tabs.currentText()=='三维断层':
                t=self.pos.value()
                self.time.setText(f'{t*self.dt:.2f} / {self.pos.maximum()*self.dt:.2f} s')
                camera.update_values(self.series[:,t])
                return
            camera.detach()
            self.cv.fault_view=None
        fig.clear()
        fig.set_layout_engine('constrained')
        try:self.drawchart(fig)
        except Exception as e:
            fig.clear();self.stop();self.empty(fig,'该结果的字段或形状不匹配，请打开全部字段与表格。\n'+str(e))
        self.cv.draw_idle()
    def drawchart(self,fig):
        r=self.r;name=self.tabs.currentText();which=self.pick.currentIndex();self.hint.clear()
        t=self.pos.value()
        if name in ['滑移分布','三维断层']:
            k='slip' if name=='三维断层' else self.slipkeys[which][1]
            a=vec(r[k]);limit=max(float(np.max(abs(a))),1e-12)
            low=0 if k=='slip' else -limit
            cm=hot if k=='slip' else heat
            if self.series is not None and k=='slip':
                a=self.series[:,t];self.time.setText(f'{t*self.dt:.2f} / {self.pos.maximum()*self.dt:.2f} s')
            if name=='三维断层':
                self.hint.setText('左键旋转 · 右键平移 · 滚轮缩放 · 双击复位')
                self.cv.fault_view=FaultView(self.cv,r,a,cm,limit,self.preset.currentIndex())
                return
            ax=fig.add_subplot(211 if has(r,'stf') else 111)
            if has(r,'stf'):
                gs=fig.add_gridspec(2,1,height_ratios=[2.25,1])
                ax.set_subplotspec(gs[0]);self.stf(fig.add_subplot(gs[1]),t if self.series is not None and k=='slip' else None)
            grid=np.atleast_2d(r.get('grid_RowCol',a.shape))
            if grid.shape[1]!=2 or np.prod(grid,axis=1).sum()!=a.size:grid=np.array([np.atleast_2d(r['slip']).shape])
            h=vec(r.get('gridsize',[1,1]));offset=0;start=0
            for j,(ny,nx) in enumerate(grid.astype(int)):
                end=start+nx*ny;w=float(nx*h[0]);height=float(ny*h[1])
                im=ax.imshow(a[start:end].reshape(ny,nx,order='F'),extent=(offset,offset+w,height,0),aspect='auto',cmap=cm,vmin=low,vmax=limit,interpolation='nearest')
                if j:ax.axvline(offset,color='white',ls='--',lw=1.25)
                ax.text(offset+w*.5,1.025,f'断层 {j+1}',transform=ax.get_xaxis_transform(),ha='center',fontsize=10,color=ink)
                offset+=w;start=end
            ax.set(xlim=(0,offset),ylim=(max(grid[:,0])*h[1],0),xlabel='沿走向累计距离 / km',ylabel='沿倾向距离 / km')
            fig.colorbar(im,ax=ax,pad=.015,label='滑移 / m')
            self.hint.setText(self.warning or f'{len(grid)} 段断层   ·   展开视图')
        elif name=='子断层时程':
            ids=np.flatnonzero(r['faultIndex'][:,0]==which+1);i=ids[self.spin.value()-1]
            lat,lon,z=r['faultCenter'][i,:3]
            self.hint.setText(f'纬度 {lat:.3f}°   经度 {lon:.3f}°   深度 {z:.2f} km')
            x=np.arange(self.series.shape[1])*self.dt
            axes=fig.subplots(2,1,sharex=True)
            for ax,y,txt,c in zip(axes,[self.series[i],r['stfsub'][:,i]*vec(r['miun'])[i]*vec(r['Sall'])[i]/3e10/self.dt],['累计合滑移 / m','矩率 / (N·m/s)'],[jade,orange]):
                ax.fill_between(x,y,color=c,alpha=.14);ax.plot(x,y,c=c);ax.set_ylabel(txt)
            axes[1].set_xlabel('时间 / s')
        elif name=='震源时间函数':
            ax=fig.subplots();self.stf(ax)
            if self.series is not None and has(r,'faultIndex') and has(r,'stfsub'):
                sf=(r['stfsub']*vec(r['miun'])*vec(r['Sall']))/3e10/self.dt
                for j in np.unique(r['faultIndex'][:,0]):
                    yy=sf[:,r['faultIndex'][:,0]==j].sum(axis=1)
                    ax.plot(np.arange(len(yy))*self.dt,yy,lw=1.4,ls='--',label='断层 '+str(int(j)))
                ax.legend(frameon=False)
            self.hint.setText(f'采样间隔  {self.dt:g} s'+('   ·   根据 IDS 子断层滑移、剪切模量与面积复算矩率' if has(r,'idsMomentRate') else ''))
        elif name=='地表投影':
            fc=r['faultCenter'];ax=fig.subplots()
            if has(r,'faultEdge') and r['faultEdge'].shape==(len(fc),4,3):
                from matplotlib.collections import PolyCollection
                polys=r['faultEdge'][:,[0,1,3,2],:2][:,:,::-1]
                ix=np.argsort(-fc[:,2])
                im=PolyCollection(polys[ix],array=vec(r['slip'])[ix],cmap=hot,edgecolors='none')
                ax.add_collection(im);ax.autoscale_view()
            else:im=ax.scatter(fc[:,1],fc[:,0],c=vec(r['slip']),cmap=hot)
            if has(r,'epi'):ax.scatter(*vec(r['epi'])[:2][::-1],marker='*',s=150,c='#ff7249',ec='white',zorder=4)
            ax.set_aspect(1/max(.01,np.cos(np.deg2rad(np.mean(fc[:,0])))));ax.set(xlabel='经度 / °',ylabel='纬度 / °')
            fig.colorbar(im,ax=ax,orientation='horizontal',pad=.09,shrink=.55,label='滑移 / m')
            self.hint.setText('断层面俯视投影   ·   星号为震中')
        elif name=='台站分布':
            txt,k=self.loc[which];p=np.atleast_2d(r[k]);ax=fig.subplots()
            ax.scatter(p[:,1],p[:,0],marker='v',s=56,color=jade,ec='white')
            if has(r,'epi'):ax.scatter(*vec(r['epi'])[:2][::-1],marker='*',s=150,c=orange,ec='white',zorder=4)
            ax.set(xlabel='经度 / °',ylabel='纬度 / °');ax.grid(alpha=.16)
            self.hint.setText(f'{txt}   ·   {len(p)} 条坐标记录')
            if len(p)<50:
                for j,point in enumerate(p):ax.annotate(str(j+1),(point[1],point[0]),xytext=(3,3),textcoords='offset points',fontsize=8)
        elif name=='波形拟合':
            title,k,m=self.waves[which];ob,sy=view2(r[k]),view2(r[m]);ix=self.spin.value()-1
            self.hint.setText(f'共 {ob.shape[1]} 道   ·   反演所用波形')
            a,b=ob[:,ix],sy[:,ix];j=ix
            if title=='远震 SH 波' and has(r,'ob_tele'):j+=view2(r['ob_tele']).shape[1]
            if title=='强震动':
                j=sum(view2(r[kk]).shape[1] for kk in ('ob_tele','ob_tele_SH') if has(r,kk))
                j+=(ix%3)*(ob.shape[1]//3)+ix//3
                if has(r,'Lenori'):a=a[:int(r['Lenori'])];b=b[:int(r['Lenori'])]
            if title=='W 相':j=ix-ob.shape[1]
            rate=vec(r['difsrate'])[j] if has(r,'difsrate') and -r['difsrate'].size<=j<r['difsrate'].size else 1
            if title=='强震动' and has(r,'difsrate') and has(r,'ob_tele'):rate=vec(r['difsrate'])[sum(view2(r[kk]).shape[1] for kk in ('ob_tele','ob_tele_SH') if has(r,kk))]
            time=np.arange(len(a))*self.dt/rate
            if has(r,'mm') and title in ['远震 P 波','远震 SH 波','全部波形','W 相']:

                if -r['mm'].size<=j<r['mm'].size:self.hint.setText(str(vec(r['mm'])[j]).strip()+'   ·   '+self.hint.text())
            if str(r.get('tag',''))=='front':
                n=r['mm'].size;comp=('EW','NS','UD')[ix//n]
                err=np.sum((a-b)**2)/np.sum(a*a)
                self.hint.setText(f"{str(vec(r['mm'])[ix%n]).strip()}   ·   {comp}   ·   {title}   ·   本道残差比 {err:.2%}")
                a,b=a*1000,b*1000
            top,bottom=fig.subplots(2,1,sharex=True,height_ratios=[2.5,1])
            top.plot(time,a,c=ink,label='观测',lw=1.6)
            local=has(r,'siteParams') and m=='syn' and has(r,'rock')
            if local:
                top.plot(time,1000*view2(r['rock'])[:,ix],c='#72859b',label='无本站响应',lw=1.05,ls='--')
            top.plot(time,b,c=orange,label='含本站响应' if local else '合成',lw=1.45)
            top.legend(frameon=False,ncol=3)
            top.set_ylabel('位移 / mm' if str(r.get('tag',''))=='front' else '振幅（原程序单位）');bottom.fill_between(time,a-b,color=jade,alpha=.6);bottom.set(xlabel='记录时间 / s' if title!='GPS' else '样点',ylabel='观测 − 合成')
            if title=='强震动':top.set_title('台站 '+str(ix//3+1)+' · 分量 '+str(ix%3+1))
        elif name=='GPS 位移':
            loc=np.atleast_2d(r['locagps']);n=len(loc)
            a,b=[vec(r[k]).reshape(n,-1,order='F')[:,which] for k in ['slipg','syng']]
            lim=max(np.max(abs(a)),np.max(abs(b)),1e-12)
            axes=fig.subplots(1,3,sharey=True)
            for ax,v,title in zip(axes,[a,b,a-b],['观测','合成','观测 − 合成']):
                im=ax.scatter(loc[:,1],loc[:,0],c=v,cmap=heat,vmin=-lim,vmax=lim,s=25,linewidths=0)
                ax.set(xlabel='经度 / °',title=title);ax.locator_params(axis='x',nbins=4)
            axes[0].set_ylabel('纬度 / °');fig.colorbar(im,ax=axes,orientation='horizontal',shrink=.52,pad=.08,label='位移 / m')
            self.hint.setText(f'{n} 个观测点')
        elif name=='GNSS 位移':
            a,b=vec(r['obs_static_gnss']),vec(r['syn_static_gnss'])
            codes=vec(r.get('static_gnss_info.componentCode',np.ones(len(a))))
            ids=vec(r.get('static_gnss_info.stationIndex',np.arange(len(a))+1))
            ok=np.ones(len(a),bool) if not which else codes==which
            if not ok.any():return self.empty(fig,'该分量没有有效观测')
            x=np.arange(ok.sum());a=a[ok];b=b[ok]
            ax,bot=fig.subplots(2,1,sharex=True,height_ratios=[2,1]);ax.bar(x-.2,a,.4,color=ink,label='观测');ax.bar(x+.2,b,.4,color='#27b6a3',label='合成');ax.legend(frameon=False);ax.set_ylabel('位移 / m')
            bot.bar(x,a-b,color=orange);bot.set_ylabel('残差 / m');bot.set_xlabel('台站序号与分量')
            step=max(1,len(x)//22)
            bot.set_xticks(x[::step],[str(int(j))+'ENU'[int(k)-1] for j,k in zip(ids[ok][::step],codes[ok][::step])],rotation=40)
            self.hint.setText(str(ok.sum())+' 个有效分量')
        elif name=='InSAR 形变':
            sl=slice(*self.edges[which-1:which+1]) if which>0 else slice(None)
            a,b=vec(r['slipsar'])[sl],vec(r['synsar'])[sl];lat,lon=r['locasar'][sl,:2].T
            limit=max(abs(a).max(),abs(b).max(),1e-12)
            axes=fig.subplots(1,3,sharey=True)
            for ax,v,title in zip(axes,[a,b,a-b],['观测','合成','观测 − 合成']):
                im=ax.scatter(lon,lat,c=v,cmap=heat,vmin=-limit,vmax=limit,s=max(3,min(18,40000/len(a))),linewidths=0,rasterized=True)
                ax.set_aspect(1/max(.01,np.cos(np.deg2rad(np.mean(lat)))));ax.set(xlabel='经度 / °',title=title);ax.locator_params(axis='x',nbins=4)
            axes[0].set_ylabel('纬度 / °');fig.colorbar(im,ax=axes,orientation='horizontal',shrink=.52,pad=.08,label='视线方向位移 / m')
            self.hint.setText(f'{len(a):,} 点   ·   均方根残差  {np.sqrt(np.mean((a-b)**2)):.4f} m')
        elif name=='迭代与误差':
            left,right=fig.subplots(1,2)
            left.plot(vec(r['rsq']),color=jade);left.set(xlabel='迭代序号',ylabel='原程序 rsq')
            pairs=[('P 波','misfit_tele_p'),('SH 波','misfit_tele_SH'),('强震动','misfitsm'),('静态 GNSS','misfit_static_gnss'),('波形合计','misfitAll')]
            vals=[(n,float(r[k])) for n,k in pairs if number(r,k)!='—']
            if vals:
                names,nums=zip(*vals);bars=right.barh(names,nums,color=jade);right.bar_label(bars,fmt='%.4g',padding=3);right.margins(x=.22)
            right.set_xlabel('归一化残差平方和')
        elif name=='应力变化':
            k=self.pick.currentText();v=view2(r[k])[:,self.spin.value()-1];ax=fig.subplots()
            if '_dep_' in k and 'latlon' in r and len(r['latlon'])==len(v):
                lat,lon=r['latlon'].T;im=ax.scatter(lon,lat,c=v,cmap=heat,s=26);fig.colorbar(im,ax=ax);ax.set(xlabel='经度 / °',ylabel='纬度 / °')
            else:ax.plot(v,color=jade);ax.set_xlabel('样点序号')
            ax.set_title(k+'  ·  原程序单位',fontsize=10)
        else:self.empty(fig,'请运行计算或打开已有结果文件。')
    def stf(self,ax,t=None):
        v=vec(self.r.get('idsMomentRate',self.r['stf']));x=np.arange(len(v))*self.dt
        if has(self.r,'idsMomentRate') and np.any(v):
            n=min(len(v),int(np.flatnonzero(v)[-1])+5)
            x=x[:n];v=v[:n]
        ax.fill_between(x,v,color='#bdebe1');ax.plot(x,v,color=jade,lw=1.8,label='总矩率')
        if t is not None:ax.axvline(x[t],c=orange,lw=1.4)
        ax.set(xlabel='时间 / s',ylabel='矩率 / (N·m/s)',xlim=(0,max(self.dt,x[-1])))

FIELDINFO={
'faultCenter':'每行一个子断层的中心纬度、经度、深度(km)、走向和倾角(°)',
'faultEdge':'子断层四角坐标，切片依次为纬度、经度、深度','grid_RowCol':'各断层段沿倾向的行数和沿走向的列数',
'faultIndex':'断层段编号、行号、列号及原始标识','gridsize':'沿走向、沿倾向的网格间距（km）','epi':'震中纬度、经度（°）',
'joinpoint':'断层段起破行、列和时间（s）','fault':'参考走向、倾角、滑动角（°）','varAngle':'相对参考滑动角的偏移（°）',
'Sall':'逐子断层面积修正系数','miun':'剪切模量（Pa）','dep':'震源深度（km）','topDepth':'断层顶深（km）',
'slip':'最终合滑移（m）','slipx':'沿走向滑移（m）','slipy':'沿上倾方向滑移（m）','slipe':'原程序东向投影（m）','slipn':'原程序北向投影（m）',
'zslip':'绘图分量，2026 版采用 slipx 和负 slipy','stf':'总震源时间函数（矩率）','stfsub':'各子断层的逐样点合成系数，静态分支无时程',
'siteParams':'台站等效响应。列依次为水平直达项系数、振子系数、频率 Hz、阻尼比、水平时延 s、竖向系数、竖向时延 s',
'rock':'更新后震源的原始合成位移，未使用本站响应，单位 m','crossH':'留出整站后，仅用另一水平分量估计本站响应，预测目标水平分量，单位 m',
'holdout':'每折留出 4 站，不使用该站记录的 60 s 位移预测，单位 m','obH':'水平分量观测位移，单位 m',
'X':'展开后的反演系数，2026 版中每个子断层内按时间排列','Xsolve':'约束求解器的解向量','trup_con':'破裂时间窗约束','rsq':'迭代过程中的目标函数记录',
'mw':'反演矩震级','misfitAll':'运动学分支的波形归一化残差平方和。静态版未赋值时显示 NaN',
'misfit_static_gnss':'静态 GNSS 归一化残差平方和','misfit_tele_p':'远震 P 波归一化残差平方和','misfit_tele_SH':'远震 SH 波归一化残差平方和','misfitsm':'强震动归一化残差平方和',
'srate':'采样率（Hz）','ob':'观测波形矩阵','syn':'合成波形矩阵','mm':'台站标识','loca':'台站纬度与经度',
'locat':'远震 P 波台站坐标','locat_sh':'远震 SH 波台站坐标','locasm':'强震动台站坐标','locaw':'W 相台站坐标',
'ob_tele':'远震 P 波观测','ob_tele_SH':'远震 SH 波观测','syn_tele':'远震 P 波合成','syn_tele_SH':'远震 SH 波合成',
'obsm':'强震动观测波形，按时间、分量和台站排列','synsm':'强震动合成波形',
'locasar':'InSAR 采样点经纬度（纬度在前）','nsar':'各景的累计行数','slipsar':'InSAR 视线向观测位移','synsar':'InSAR 视线向合成位移',
'obs_static_gnss':'静态 GNSS 有效分量观测','syn_static_gnss':'静态 GNSS 有效分量合成','loca_static_gnss':'静态 GNSS 台站位置',
'slipg':'GPS 观测位移','syng':'GPS 合成位移','locagps':'GPS 台站位置','isStatic':'1 为静态反演，0 为运动学反演',
'insar':'纬度、经度、视线向位移以及东、北、上投影系数','gps':'纬度、经度、东向、北向和垂向位移',
'gnss':'纬度、经度、东向和北向位移、两分量的不确定性和启用标志','earth':'深度、P 波速度、S 波速度和密度',
'da':'震中距与方位角','ts':'到时信息','leng':'记录长度','leng_before':'到时前长度','g':'格林函数矩阵','difsrate':'原记录和反演采样率之比'}
