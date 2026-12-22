from pathlib import Path
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QGridLayout,QTableWidget,QTableWidgetItem,
    QHeaderView,QTabWidget,QWidget,QLineEdit,QFileDialog)
from spgrn import Input,PARAMS,BINARY,val,ROOT
from design import row,btn,label
from charts import safe,combo
class Builder(QDialog):
    def __init__(self,selection,path):
        super().__init__(selection);self.target=selection;self.setWindowTitle('IDS 建库参数  /  SPGRN');self.resize(986,706)
        self.model=m=Input(path)
        self.source=Path(path)
        box=QVBoxLayout(self);box.setContentsMargins(24,20,24,18);box.setSpacing(13)
        box.addWidget(row(label('格林函数建库','sub'),None,label('速度响应  /  球对称分层地球','green')))
        box.addWidget(label('每次建库都重新计算频谱。深度表会参与整个模型的分层，正式计算请保留完整的深度表。','hint',True))
        tabs=self.tabs=QTabWidget();box.addWidget(tabs,1)
        w=QWidget();g=QGridLayout(w);g.setHorizontalSpacing(22);g.setContentsMargins(20,12,22,12)
        tabs.addTab(w,'采样与波型');self.edits=[]
        for j,(title,value) in enumerate(zip(PARAMS,m.values)):
            r,c=j%11,j//11*2
            g.addWidget(label(title),r,c)
            if j in BINARY:
                item=combo(['关闭','启用']);item.setCurrentIndex(int(value))
            else:item=QLineEdit(str(value))
            g.addWidget(item,r,c+1);self.edits.append(item)
        def page(name,headers,values):
            w=QWidget();l=QVBoxLayout(w)
            t=QTableWidget(0,len(headers));t.setHorizontalHeaderLabels(headers)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            t.setAlternatingRowColors(True)
            for values_row in values:self.insert(t,values_row)
            if name=='震源深度':
                self.steps=[QLineEdit(str(n)) for n in (1,99,2,1)]
                l.addWidget(row(label('起点'),self.steps[0],label('终点'),self.steps[1],label('步长'),self.steps[2],label('半径'),self.steps[3],label('km'),btn('替换深度表',self.fill)))
            else:l.addWidget(label('按深度从浅到深填写。间断面上下两侧可用两行相同深度表示。','hint'))
            l.addWidget(t,1)
            l.addWidget(row(btn('添加一行',lambda:self.insert(t,[])),btn('删除选中行',lambda:self.remove(t)),None,label('可双击单元格修改数值','hint')))
            tabs.addTab(w,name);return t
        self.depth=page('震源深度',['震源深度 / km','震源半径 / km'],m.depths)
        self.earth=page('地下介质',['深度 / km','Vp / (km/s)','Vs / (km/s)','密度 / (g/cm³)','Qp','Qs'],m.layers)
        self.status=label('','green',True)
        box.addWidget(row((self.status,1),btn('检查参数',self.check,'check'),btn('另存并使用',self.save,'save','go')))
        self.check()
    @staticmethod
    def insert(t,values):
        i=t.rowCount();t.insertRow(i)
        for j,x in enumerate(values):t.setItem(i,j,QTableWidgetItem(str(x)))
    @staticmethod
    def remove(t):
        for i in sorted({x.row() for x in t.selectedIndexes()},reverse=True):t.removeRow(i)
    @safe
    def fill(self):
        a,b,step,r=[val(w.text()) for w in self.steps]
        if not 0<a<=b or step<=0 or r<0 or (b-a)/step>=3000:raise ValueError('检查深度范围、间距与半径')
        self.depth.setRowCount(0)
        for i in range(1+int((b-a)/step+1e-8)):self.insert(self.depth,[round(a+i*step,8),r])
        self.check()
    def read(self):
        def table(t):
            def text(i,j):
                item=t.item(i,j)
                if not item or not item.text().strip():raise ValueError(f'表格第 {i+1} 行第 {j+1} 列为空')
                return val(item.text())
            return [[text(i,j) for j in range(t.columnCount())] for i in range(t.rowCount())]
        m=self.model
        m.values=[x.currentIndex() if i in BINARY else val(x.text()) for i,x in enumerate(self.edits)]
        m.layers=table(self.earth);m.depths=table(self.depth)
        return m.check()
    @safe
    def check(self):
        m=self.read()
        self.status.setText(f'{len(m.depths)} 层 × {m.nr} 距离点 × 10 分量 × {m.nt} 点   ·   时域库约 {m.size/1e6:,.2f} MB，另需频谱空间')
    @safe
    def save(self):
        m=self.read()
        path=QFileDialog.getSaveFileName(self,'保存建库参数','ids-model.inp','SPGRN 输入 (*.inp)')[0]
        if path:
            p=Path(path)
            if p.resolve()==self.source.resolve() or ROOT.resolve() in p.resolve().parents:raise ValueError('请另存到个人目录，保留原模板。')
            p.write_bytes(m.data());self.target.set(str(p));self.accept()
