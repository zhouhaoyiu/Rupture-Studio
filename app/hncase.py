"""Huining fixed case. Keep personal observations outside the installed application."""
from pathlib import Path
import hashlib, json, os, shutil, sys
from PySide6.QtWidgets import QDialog, QVBoxLayout, QFileDialog, QLineEdit, QComboBox, QMessageBox
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from design import label, btn, row
from fields import ROOT

CASE='会宁响应版'
PREVIOUS='会宁修复版'
LIB='会宁格林函数-双精度'
SPECTRUM='会宁振幅复算'
def locate_case(case=CASE):
    for ref in (Path(sys.executable).absolute(),ROOT,Path.cwd()):
        for p in list(ref.parents)[:7]+[ref]:
            for a in (p,p/'outputs'):
                if (a/case/'复算/input.mat').is_file():return a/case
    return Path.home()/case

def inputs(root,lib):
    target=Path(root)/'复算'
    path=Path(lib)
    for p,h in [(target/'input.mat','dc378406dd00a13376f61db11ad9f116400ff3a2232cf0e28283d34b20bb2a83'),
                (target/'verification.json','5189baae26c2a29d371b987e4a18af3fd5471e74aa0c9d42c30ea264730d38a9'),
                (path/'GreenInfo.dat','80f894256b3c143b9722c1563fe0bd8d112c3d1c9bbce757e92426156070f09c')]:
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=h:
            raise ValueError('请核对会宁复算输入和双精度库，当前文件缺失或版本不符。\n'+str(p))
    return target

def stage(p,cfg,d):
    from engines import quote
    author=Path(cfg['3']).expanduser().absolute()
    root=inputs(p['_hn_case'],p['pathg'])
    for f in ('input.mat','verification.json'):shutil.copy2(root/f,d/f)
    method='run_hn_previous' if p.get('_previous') else 'run_hn_search'
    script=ROOT/'samples'/(method+'.m')
    shutil.copy2(script,d/script.name)
    lines=[method+'('+quote(author)+','+quote(Path(p['pathg']).absolute())+',pwd);',
           "copyfile('plane%d.mat','answer.mat');"%p['inMt']]
    (d/'calc.m').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    data=dict(module=3,params=p,engine=str(author),case='huining',solver_sha256=hashlib.sha256(script.read_bytes()).hexdigest())
    (d/'project.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf8')
    return [cfg['matlab']]+(['-wait'] if os.name=='nt' else [])+['-batch','calc'],{}

class CaseDialog(QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.setWindowTitle('会宁 M5.8  ·  双节面复算')
        self.resize(715,482)
        box=QVBoxLayout(self);box.setContentsMargins(24,24,24,24);box.setSpacing(13)
        box.addWidget(label('会宁  /  有限断层与台站响应','title'))
        box.addWidget(label('使用会宁 20 个 HN 台站，固定 60 s 和 0.08–0.45 Hz。起裂位置来自 1,215 个候选点。两种节面均采用非负约束反演与五折台站检验。','hint',True))
        self.method=QComboBox()
        self.method.addItems(['估计台站响应并更新震源','上一版 · 只反演震源','振幅复算 · 波形与频谱联合拟合 + 浅层场地修正'])
        box.addWidget(row(label('反演方式'),(self.method,1)))
        self.method.currentIndexChanged.connect(self.change_method)
        path=locate_case()
        self.folder=QLineEdit(str(path));self.lib=QLineEdit(str(path.parent/LIB/'green_func'))
        for title,field in [('会宁结果目录',self.folder),('双精度 green_func',self.lib)]:
            cap=label(title);cap.setMinimumWidth(143)
            line=row(cap,(field,1),btn('选择',lambda f=field:self.browse(f),'folder'))
            box.addWidget(line)
            if field is self.lib:self.librow=line
        self.plane=QComboBox();self.plane.addItems(['节面 1   ·   75° / 45° / 95°','节面 2   ·   248° / 45° / 85°'])
        box.addWidget(row(label('优先显示'),(self.plane,1),btn('查看选中节面',lambda:self.choose(2),'result')))
        self.standard='响应版使用本站记录估计放大和时延。请切换到“五折留出预测”检查未知台站。两面均保存，重算需 MATLAB 和原版 IDS 2020。'
        self.caption=label(self.standard,'hint',True)
        box.addWidget(self.caption)
        box.addStretch()
        box.addWidget(row(btn('反演报告',self.report,'result'),btn('144 站实测检验',self.fieldreport,'result'),None,btn('取消',self.reject),btn('重新反演两个节面',lambda:self.choose(1),'play','go')))
    def change_method(self,i):
        variant=[CASE,PREVIOUS,SPECTRUM][i]
        self.librow.setVisible(i!=2)
        self.caption.setText('读取会宁振幅复算包的观测和预计算格林函数，按各折已搜索的位置重新求解两个节面，无需 MATLAB。Vs30 为网格估计值。请查看留站误差。' if i==2 else self.standard)
        path=Path(self.folder.text()).parent/variant
        if not (path/'复算/input.mat').is_file():path=locate_case(variant)
        self.folder.setText(str(path))
        if (path/'复算/input.mat').is_file():
            if (path.parent/LIB/'green_func').is_dir():self.lib.setText(str(path.parent/LIB/'green_func'))
    def browse(self,field):
        path=QFileDialog.getExistingDirectory(self,'选择文件夹',field.text())
        if path:
            field.setText(path)
            if field is self.folder and (Path(path).parent/LIB/'green_func').is_dir():
                self.lib.setText(str(Path(path).parent/LIB/'green_func'))
    def fieldreport(self):
        p=Path(self.folder.text())/'index.html' if self.method.currentIndex()==2 else Path(self.folder.text()).parent/'会宁实测联动'/'index.html'
        if not p.is_file():
            path=QFileDialog.getExistingDirectory(self,'选择已解压的“会宁实测联动”目录')
            if not path:return
            p=Path(path)/'index.html'
        if p.is_file():QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.absolute())))
        else:QMessageBox.warning(self,'实测检验','目录中未找到 index.html。')
    def report(self):
        p=Path(self.folder.text())/'index.html'
        if p.is_file():QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.absolute())))
        else:QMessageBox.warning(self,'对照报告','请选择解压后的会宁结果目录。')
    def choose(self,action):
        try:
            if self.method.currentIndex()==2:
                from hnspectrum import verify_directory
                verify_directory(self.folder.text())
                if action==2 and not (Path(self.folder.text())/f'plane{self.plane.currentIndex()+1}.mat').is_file():raise ValueError('本目录中没有选定节面的结果。')
            elif action==1:inputs(self.folder.text(),self.lib.text())
            elif not (Path(self.folder.text())/f'plane{self.plane.currentIndex()+1}.mat').is_file():
                raise ValueError('未找到对应 MAT，请先选择会宁修复版目录。')
        except Exception as exc:
            QMessageBox.warning(self,'检查会宁目录',str(exc));return
        self.done(action)

