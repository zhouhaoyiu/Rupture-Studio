"""Inspect native outputs without treating a single MPI tile as the full domain."""
from pathlib import Path
import numpy as np
from PySide6.QtWidgets import QCheckBox
import tiles
from netCDF4 import Dataset
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import (QDialog,QListWidget,QLineEdit,QVBoxLayout,QComboBox,
    QPushButton,QFileDialog,QSlider,QSpinBox,QMessageBox,QSizePolicy)
from design import panel,row,btn,label
from plots import Canvas,heat,sea
from results import LOCK,read_sac

class Explorer(QDialog):
    def __init__(self,folder,parent):
        super().__init__(parent)
        self.folder=Path(folder)
        self.setWindowTitle('CGFD3D    /    原生结果浏览器')
        self.resize(min(1180,parent.width()),min(780,parent.height()))
        self.setMinimumSize(870,580)
        self.timer=QTimer(self,interval=160)
        self.timer.timeout.connect(self.advance)
        self.files=sorted([p for p in self.folder.rglob('*') if p.suffix.lower() in ('.sac','.nc') and p.is_file()],key=lambda p:(p.suffix,p.name))
        if not self.files:raise ValueError('该文件夹没有 SAC 或 NetCDF 文件。')
        root=QVBoxLayout(self)
        root.setContentsMargins(18,15,18,18)
        root.addWidget(row(label('原生输出','title'),label(f'{len(self.files)} 个文件','hint'),None,btn('导出图片',self.save,'export'),btn('关闭',self.close)))
        card,l=panel(False,'card',14,15)
        root.addWidget(card,1)
        left,ll=panel()
        left.setFixedWidth(258)
        l.addWidget(left)
        self.search=QLineEdit()
        self.search.setPlaceholderText('筛选文件名或分量')
        self.search.textChanged.connect(self.filter)
        ll.addWidget(self.search)
        self.names=QListWidget()
        self.names.setStyleSheet('QListWidget{background:#f5f8fa;border:0;padding:4px;} QListWidget::item{padding:6px;border-radius:4px;} QListWidget::item:selected{background:#d6efed;color:#07645f;}')
        self.names.currentRowChanged.connect(self.load)
        ll.addWidget(self.names,1)
        body,bl=panel()
        l.addWidget(body,1)
        self.var=QComboBox()
        self.var.currentIndexChanged.connect(self.variable)
        self.info=label('','hint',True)
        self.join=QCheckBox('拼接全域')
        self.join.toggled.connect(self.draw)
        self.variables=row(label('变量','hint'),self.var,self.join,None)
        bl.addWidget(row(self.variables,(self.info,1)))
        self.fig=Canvas()
        bl.addWidget(self.fig,1)
        self.play=btn('播放',self.toggle,'play')
        self.pos=QSlider(Qt.Orientation.Horizontal)
        self.pos.valueChanged.connect(self.draw)
        self.index=QSpinBox()
        self.index.setStyleSheet('QSpinBox{padding:5px 8px; min-width:60px;}')
        self.index.valueChanged.connect(self.draw)
        self.counter=label('','hint')
        self.z=row(label('切层','hint'),self.index)
        self.spin=row(self.play,(self.pos,1),self.counter,self.z)
        bl.addWidget(self.spin)
        self.note=label('','hint',True)
        bl.addWidget(self.note)
        self.filter('')
    def filter(self,query):
        self.pause()
        self.visibleFiles=[p for p in self.files if query.lower() in p.name.lower()]
        self.names.blockSignals(True)
        self.names.clear()
        self.names.addItems([p.name for p in self.visibleFiles])
        self.names.blockSignals(False)
        if self.visibleFiles:self.names.setCurrentRow(0)
        else:
            self.fig.figure.clear()
            self.fig.draw_idle()
            self.note.setText('没有匹配的文件。')
            self.info.clear()
            self.spin.hide()
            self.variables.hide()
    def load(self,i):
        if i<0:return
        self.pause()
        self.path=self.visibleFiles[i]
        self.nc=self.path.suffix.lower()=='.nc'
        self.variables.setVisible(self.nc)
        self.spin.hide()
        try:
            if self.nc:
                with LOCK,Dataset(self.path) as f:
                    keys=sorted([k for k,v in f.variables.items() if 0<len(v.shape)<=4 and v.size],key=lambda k:k=='time')
                self.var.blockSignals(True)
                self.var.clear()
                self.var.addItems(keys)
                self.var.blockSignals(False)
                self.variable()
            else:
                t,w=read_sac(self.path)
                ax=self.fig.axis()
                self.fig.figure.subplots_adjust(left=.15,right=.95,bottom=.16,top=.86)
                ax.plot(t,w,color='#097e83',lw=1.2)
                ax.set(xlabel='SAC 时间  /  s',ylabel='原始振幅',xlim=(t[0],t[-1]))
                ax.set_title(self.path.name,pad=14,fontsize=12)
                ax.grid(ls=':',alpha=.4)
                self.fig.draw_idle()
                self.info.setText(f'SAC    /    {len(t)} 点    /    采样间隔 {t[1]-t[0]:.6g} s')
                self.note.setText(f'沿用原始振幅与文件头时间。绝对峰值为 {np.max(abs(w)):.7g}。')
        except Exception as e:self.error(e)
    def variable(self,*_):
        self.pause()
        try:
            key=self.var.currentText()
            with LOCK,Dataset(self.path) as f:
                v=f[key]
                self.dims=v.dimensions
                self.shape=v.shape
            supported=(self.folder.parent/'case.json').is_file() and sum(x>1 for i,x in enumerate(self.shape) if self.dims[i]!='time')>=2
            self.join.setEnabled(supported)
            if not supported:self.join.blockSignals(True);self.join.setChecked(False);self.join.blockSignals(False)
            self.info.setText('  ×  '.join(f'{a} {b}' for a,b in zip(self.dims,self.shape)))
            self.is_time=self.dims[0]=='time' and len(self.shape)>=2
            self.rest=[i for i,n in enumerate(self.shape) if n>1 and not (i==0 and self.is_time)]
            self.slice=self.rest[0] if len(self.rest)>2 else None
            for ctrl,lim in [(self.pos,self.shape[0] if self.is_time else 1),(self.index,self.shape[self.slice] if self.slice is not None else 1)]:
                ctrl.blockSignals(True)
                ctrl.setRange(0,lim-1)
                ctrl.setValue(lim//2)
                ctrl.blockSignals(False)
            self.spin.setVisible(self.is_time or self.slice is not None)
            self.z.setVisible(self.slice is not None)
            self.play.setVisible(self.is_time)
            self.pos.setVisible(self.is_time)
            self.draw()
        except Exception as e:self.error(e)
    def draw(self,*_):
        try:
            n=self.pos.value()
            key=self.var.currentText()
            idx=[slice(None) if x>1 else 0 for x in self.shape]
            if self.is_time:idx[0]=n
            if self.slice is not None:idx[self.slice]=self.index.value()
            axes=[k for k,x in zip(self.dims,idx) if isinstance(x,slice)]
            with LOCK,Dataset(self.path) as f:
                a=f[key][tuple(idx)]
                stamp=f"    t = {float(f['time'][n]):.5g} s" if self.is_time and 'time' in f.variables else ''
            if self.join.isChecked():a=tiles.assembled(self.path,key,idx)
            ax=self.fig.axis()
            self.fig.figure.subplots_adjust(left=.14,right=.90,bottom=.14,top=.87)
            values=np.ma.masked_invalid(a)
            if values.ndim==2:
                sm=ax.imshow(values,cmap=heat if np.min(values)<0 else sea,origin='lower',interpolation='nearest',aspect='auto')
                if np.min(values)<0:
                    vmax=float(np.max(abs(values)))
                    sm.set_clim(-vmax,vmax)
                unit='  /  全域采样索引' if self.join.isChecked() else '  /  分块索引'
                ax.set(xlabel=axes[-1]+unit,ylabel=axes[0]+unit)
                self.fig.figure.colorbar(sm,ax=ax,shrink=.90,pad=.04)
            elif values.ndim==1:
                ax.plot(values,color='#097e83')
                ax.set_xlabel(axes[0]+'  /  分块索引')
            else:ax.text(.5,.5,str(values),ha='center')
            ax.set_title((tiles.stem(self.path) if self.join.isChecked() else self.path.name)+'     '+key+stamp,fontsize=11.5,pad=12)
            self.fig.draw_idle()
            self.counter.setText((f'{n+1} / {self.shape[0]}' if self.is_time else '')+('     '+self.dims[self.slice] if self.slice is not None else ''))
            self.note.setText('全域拼接已核对覆盖范围。显示原始单位，逐帧定标。上方维度为所选文件的尺寸。' if self.join.isChecked() else '展示单个原始分块，含文件自带的边缘网格。逐帧定标，坐标为索引。')
        except Exception as e:self.error(e)
    def error(self,e):
        self.pause()
        self.fig.figure.clear()
        self.fig.draw_idle()
        self.note.setText('无法读取文件。'+str(e))
    def toggle(self):
        if self.timer.isActive():self.pause()
        else:
            if self.pos.value()==self.pos.maximum():self.pos.setValue(0)
            self.play.setText('暂停')
            self.timer.start()
    def advance(self):
        if self.pos.value()==self.pos.maximum():self.pause()
        else:self.pos.setValue(self.pos.value()+1)
    def pause(self):
        self.timer.stop()
        self.play.setText('播放')
    def save(self):
        self.pause()
        name=QFileDialog.getSaveFileName(self,'导出当前图片','CGFD3D.png','PNG (*.png)')[0]
        if name:
            try:self.fig.figure.savefig(name,dpi=280,bbox_inches='tight')
            except Exception as e:QMessageBox.warning(self,'保存失败',str(e))
    def done(self,code):
        self.pause()
        super().done(code)
