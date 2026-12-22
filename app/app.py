from PySide6.QtWidgets import *
from PySide6.QtGui import QDesktopServices,QIcon,QFontDatabase,QFont,QPalette,QColor
from PySide6.QtCore import Qt,QSettings,QUrl,QThread,Signal
from design import panel,btn,group,label,row,scroll,pix,STYLE
from charts import Viewer,Inspect,combo,safe,readmat,readfile,whosmat
from engines import *
from observations import Editor,FORMATS
from dataio import forward,history
import hnforward
import numpy as np
import os,sys,traceback,subprocess,time,signal,ast
logo="""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><rect width="256" height="256" rx="56" fill="#112e42"/><path d="M31 158L109 202L143 147L220 190L220 164L145 120L109 175L31 131Z" fill="#2a958f"/><path d="M31 112L109 156L143 101L220 144L220 118L145 74L109 129L31 85Z" fill="#6ae2cc"/><circle cx="145" cy="56" r="13" fill="#ffb375"/></svg>"""
def launch(path):QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
def writejson(path,val):Path(path).write_text(json.dumps(val,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def read_cfs(root,conf):
    cfg=ini(conf);s=cfg['fixed_obs_depth'];axes=[]
    for code in ['lat','lon']:
        a,b=ast.literal_eval(s['obs_'+code+'_range'])
        axes.append(np.linspace(a,b,int(np.ceil((b-a)/float(s['obs_delta_'+code]))+1)))
    data={'latlon':np.stack(np.meshgrid(*axes,indexing='ij'),axis=-1).reshape(-1,2)}
    files=sorted([f for f in root.rglob('*') if f.suffix in ('.csv','.npy')],key=lambda p:(not p.name.startswith('cfs'),p.name))
    for f in files:data[f.relative_to(root).as_posix()]=next(iter(readfile(f).values()))
    if not files:raise ValueError('没有找到应力计算结果')
    return data
class Task(QThread):
    message=Signal(str);ended=Signal(bool,str)
    def __init__(self,i,p,cfg,d):
        super().__init__();self.i=i;self.p=p;self.cfg=cfg.copy();self.d=d;self.process=None;self.cancelled=False
    def stop(self):
        self.cancelled=True
        proc=self.process
        if proc and proc.poll() is None:
            if os.name=='nt':subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],creationflags=0x08000000)
            else:
                try:os.killpg(proc.pid,signal.SIGTERM)
                except ProcessLookupError:pass
    def run(self):
        ok=False;msg='';d=self.d
        try:
            writejson(d/'status.json',{'status':'running'})
            self.message.emit('正在准备独立计算目录…\n'+str(d))
            if self.i==3 and self.p.get('_spectral'):
                from hnspectrum import run,HASH
                writejson(d/'project.json',dict(module=3,params=self.p,case='huining_spectrum',input_manifest=HASH))
                with (d/'run.log').open('w',encoding='utf8') as log:
                    def report(line):
                        if self.cancelled:raise RuntimeError('已取消')
                        log.write(line+'\n');log.flush();self.message.emit(line)
                    run(self.p['_hn_case'],d,self.p['inMt'],report)
                ok=True;msg='会宁振幅复算完成'
                return
            args,extra=prepare(self.i,self.p,self.cfg,d)
            if self.cancelled:raise RuntimeError('已取消')
            env=os.environ.copy()
            for k in list(env):
                if k.startswith(('DYLD_','_PYI_','QT_','PYTHON')):env.pop(k,None)
            env.update(extra)
            opts={'creationflags':0x08000000} if os.name=='nt' else {'start_new_session':True}
            with (d/'run.log').open('w',encoding='utf8') as log:
                build=self.i==3 and self.p['_build']
                if build and self.p['_build']==2:
                    from spgrn import boxed
                    rc=boxed(self,d,self.cfg['3'],self.cfg['boxed'],env,log)
                else:
                    if build and os.name=='nt':
                        startup=subprocess.STARTUPINFO()
                        startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW
                        startup.wShowWindow=0
                        opts={'creationflags':subprocess.CREATE_NEW_CONSOLE,'startupinfo':startup}
                    self.process=subprocess.Popen(args,cwd=d,env=env,stdin=subprocess.PIPE if build else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf8',errors='replace',**opts)
                    if self.cancelled:self.stop()
                    elif build:
                        self.process.stdin.write('offshore.inp\n');self.process.stdin.close()
                    last=0
                    for line in self.process.stdout:
                        log.write(line);log.flush()
                        if time.time()-last>.1 or '%' not in line:self.message.emit(line.rstrip());last=time.time()
                    rc=self.process.wait()
            if self.cancelled:raise RuntimeError('已取消')
            if rc:raise RuntimeError('原程序退出，返回码 '+str(rc)+'。请查看下方日志。')
            if build:
                from spgrn import verify
                self.message.emit('正在检查各层的记录长度、标记与全部数值…')
                verify(d)
                self.message.emit('已检查各层数据，文件校验值保存在 manifest.json。')
            if not build and self.i!=4 and not (d/'answer.mat').is_file():raise RuntimeError('未生成反演结果')
            ok=True;msg='计算完成'
        except Exception as e:msg=str(e)
        finally:
            if self.i==4 and (d/'case.ini').exists():
                cfg=ini(d/'case.ini');link=Path(cfg['path']['path_output'])
                if os.name=='nt' and link.parent==Path.home() and link.name.startswith('rs_'):
                    try:
                        shutil.copytree(link,d/'out',dirs_exist_ok=True)
                        shutil.rmtree(link)
                    except Exception as exc:ok=False;msg='未能归档，应力输出目录为 '+str(link)+' · '+str(exc)
                if link.is_symlink() and link.resolve()==(d/'out').resolve() and link.parent.parent==Path('/tmp'):
                    link.unlink();link.parent.rmdir()
                if not link.exists():
                    cfg['path']['path_output']=str(d/'out')
                    with (d/'case.ini').open('w',encoding='utf8') as f:cfg.write(f)
            writejson(d/'status.json',{'status':'done' if ok else 'stopped' if self.cancelled else 'failed','detail':msg})
            self.ended.emit(ok,msg)

class Selection(QWidget):
    def __init__(self,host,key,default,kind,settings=False):
        super().__init__();self.host=host;self.key=key;self.val=default;self.kind=kind;self.parts=[]
        box=QHBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(6)
        if isinstance(kind,list):
            w=combo(kind);w.setCurrentIndex(default);box.addWidget(w);self.parts=[w]
        else:
            for n in default if isinstance(default,list) else [default]:
                w=QLineEdit(str(n));w.setMinimumWidth(30);w.setClearButtonEnabled(isinstance(n,str));box.addWidget(w,1);self.parts.append(w)
                if not isinstance(n,str):w.setAlignment(Qt.AlignmentFlag.AlignRight)
                if kind in ('dir','file'):
                    w.setPlaceholderText('请选择路径');w.setToolTip(str(n))
                    box.addWidget(btn('浏览',self.browse,'folder'))
                    if not settings:box.addWidget(btn('查看',self.preview,style='link'))
                    if not settings and host.i==0 and key in FORMATS:box.addWidget(btn('新建',lambda:Editor(self).exec(),style='link'))
    def read(self):
        if isinstance(self.kind,list):return self.parts[0].currentIndex()
        if isinstance(self.val,str):return self.parts[0].text().strip()
        def parse(w):
            try:v=float(w.text().strip())
            except ValueError:raise ValueError('请检查数值 · '+self.key)
            if not math.isfinite(v):raise ValueError('需要有限数值 · '+self.key)
            return int(v) if v.is_integer() else v
        nums=[parse(w) for w in self.parts]
        return nums if isinstance(self.val,list) else nums[0]
    def set(self,v):
        if isinstance(self.kind,list):self.parts[0].setCurrentIndex(v)
        else:
            for w,n in zip(self.parts,v if isinstance(v,list) else [v]):w.setText(str(n))
    def browse(self):
        path=(QFileDialog.getExistingDirectory(self,'选择文件夹') if self.kind=='dir' else QFileDialog.getOpenFileName(self,'选择文件')[0])
        if path:self.set(path)
    @safe
    def preview(self):
        f=resolve(self.host.config()[str(self.host.i)],self.read())
        if not f or not f.exists():raise ValueError('未找到所选文件或目录')
        if self.key=='pathg':
            from green import GreenView
            GreenView(f,self).exec();return
        if f.is_dir():launch(f);return
        if f.suffix.lower()=='.inp':
            dialog=QDialog(self);dialog.setWindowTitle(f.name);dialog.resize(800,600)
            box=QVBoxLayout(dialog);t=QPlainTextEdit(f.read_text(encoding='utf8',errors='replace'));t.setReadOnly(True);box.addWidget(t);dialog.exec();return
        Inspect(f.name,f,self).exec()
TIPS={
'断层几何':'纬度在前，经度在后。行沿倾向，列沿走向，编号从 1 开始。换地震时请核对地表锚点和缓存。',
'观测与权重':'权重填 0 可关闭这类观测。2026 版关闭所有波形和 GPS，仅保留静态 GNSS 或 InSAR，即进行静态反演。',
'远震 P':'使用预计算缓存时，缓存已包含预处理的观测和格林函数。调整记录或更换断层后，请重新计算或另选缓存。',
'远震 SH':'重新计算时与 P 波共用远震格林函数目录。2026 示例直接读取 obg_tele_SH.mat。',
'强震动':'核对平动、转动和频带。若没有预计算缓存，需提供匹配的格林函数库。',
'W 相':'2026 发布包缺少类型 0 的函数。类型 1 还要求补充 obc 与 G2。没有这些数据请保持权重为 0。',
'地表形变':'静态 GNSS 可逐分量缺测。InSAR 使用视线方向位移。点击查看可检查原始 MAT 数据的字段与尺寸。',
'数据与任务':'计算目录自动创建。可选择包含 grn_s 或 grn_d 的旧输出目录复用应力库，软件会复制到新任务。',
'强震动与格林函数':'事件目录需包含事件清单和台站数据子目录。“查看”可检查格林函数库和预览波形。offshore 示例库适用于原建库参数，换地区需核对速度模型和覆盖范围。'}
class Window(QMainWindow):
    def __init__(self):
        super().__init__();self.resize(1350,865);self.setMinimumSize(1080,700)
        size=QApplication.primaryScreen().availableGeometry().size()
        self.resize(min(1380,size.width()-40),min(890,size.height()-54))
        self.setWindowTitle('震源工坊   ·   Rupture Studio');self.setWindowIcon(QIcon(pix(logo,256)))
        self.settings=QSettings('SeismicTools','RuptureStudio');self.job=None;self.jobdir=None;self.i=-1;self.childrenCG=[];self.drafts={}
        root,l=panel(False,'base',0,0);self.setCentralWidget(root)
        sidebar,col=panel(True,'sidebar',(13,24,13,22),9);sidebar.setFixedWidth(213);l.addWidget(sidebar)
        mark=label();mark.setPixmap(pix(logo,46));br,b=panel(space=1);b.addWidget(label('震源工坊','brand'));b.addWidget(label('Rupture Studio','brandHint'))
        col.addWidget(row(mark,br,None));col.addSpacing(24)
        col.addWidget(label('  计算模块','sidehint'));self.mode=combo(NAMES);self.mode.setObjectName('mode');col.addWidget(self.mode);col.addSpacing(18)
        self.nav=QButtonGroup(self)
        self.titles=['结果分析','模型与观测','计算记录','CGFD3D 联动','计算环境']
        for i,(title,key) in enumerate(zip(self.titles,['result','model','run','cube','set'])):
            item=btn('  '+title,lambda n=i:self.go(n),key,'nav');item.setCheckable(True);self.nav.addButton(item,i);col.addWidget(item)
        col.addStretch();col.addWidget(label('  随包算例','sidehint'))
        for title,kind in [('运动学反演','kinematic'),('静态反演','static'),('IDS 破裂过程','ids'),('定深应力','cfs')]:
            col.addWidget(btn('  '+title,lambda x=kind:self.sample(x),'play','nav'))
        col.addSpacing(4);col.addWidget(btn('  中文指南',lambda:launch(ROOT/'manual.html'),'help','nav'))
        main,body=panel(True,pad=0,space=0);l.addWidget(main,1)
        top,tl=panel(False,'bar',(24,14,24,14),10);body.addWidget(top)
        self.title=label('','title');tl.addWidget(self.title);tl.addStretch()
        tl.addWidget(btn('打开工程',self.open,'folder'));tl.addWidget(btn('保存参数',self.save,'save'));tl.addWidget(btn('读取结果',self.read,'result'))
        self.runbutton=btn(' 开始计算',self.start,'play','go');tl.addWidget(self.runbutton)
        frame,bl=panel(pad=(22,18,22,20));body.addWidget(frame,1);self.stack=QStackedWidget();bl.addWidget(self.stack)
        self.viewer=Viewer();self.stack.addWidget(self.viewer)
        self.edit=QWidget();self.stack.addWidget(self.edit)
        self.stack.addWidget(self.monitor());self.stack.addWidget(self.linker());self.stack.addWidget(self.prefs())
        self.mode.currentIndexChanged.connect(self.module);self.module(0);self.sample('kinematic')
    def go(self,n):
        if n!=0:self.viewer.stop()
        self.nav.button(n).setChecked(True);self.stack.setCurrentIndex(n);self.title.setText(self.titles[n])
    def module(self,i):
        if self.i>=0:
            try:self.drafts[self.i]=self.values()
            except ValueError:pass
        self.i=i;self.edits={}
        self.stack.removeWidget(self.edit);self.edit.deleteLater()
        self.edit,l=panel(False,space=14);self.stack.insertWidget(1,self.edit)
        nav,c=panel(True,'card',11,5);nav.setFixedWidth(187)
        l.addWidget(nav);pages=QStackedWidget();l.addWidget(pages,1)
        self.groups=QButtonGroup(self.edit)
        data=self.drafts.get(i,defaults(i))
        for idx,(title,items) in enumerate(fields(i).items()):
            bt=btn(title,lambda n=idx:pages.setCurrentIndex(n),style='tab');bt.setCheckable(True);c.addWidget(bt);self.groups.addButton(bt,idx)
            card,box=panel(True,'card',20,13)
            box.addWidget(row(label(title,'sub'),None,label(NAMES[i],'green')))
            tip=TIPS.get(title,'参数按所选原程序传入。路径可相对原程序目录填写，任务目录将保留本次参数。')
            if i in [1,2] and title in ['断层几何','观测与权重','W 相','地表形变']:tip='请选用与此版本匹配的模型和数据。启用的数据类型必须提供对应的文件。'
            if i==1 and title=='远震 P':tip='发布包未含示例所指的 ob_tele.mat。请提供匹配文件，或在观测与权重页关闭远震。'
            box.addWidget(label(tip,'hint',True))
            for k,t,v,kind in items:
                f=Selection(self,k,v,kind);self.edits[k]=f
                f.set(data.get(k,v));cap=label(t);cap.setFixedWidth(225);cap.setToolTip(k)
                box.addWidget(row(cap,(f,1)))
            box.addStretch();pages.addWidget(scroll(card))
        self.groups.button(0).setChecked(True);c.addStretch()
        if i==0:
            def refresh(*args):
                dual=not self.edits['_planes'].read()
                for k in ['_sd2','_size2','_use1','_use2','shift2_km']:self.edits[k].setEnabled(dual)
                for n in '12':self.edits['_anchor'+n].setEnabled(dual and bool(self.edits['_use'+n].read()))
            for key in ['_planes','_use1','_use2']:self.edits[key].parts[0].currentIndexChanged.connect(refresh)
            refresh()
            c.addWidget(btn('静态权重预设',self.static))
        if i in [1,2]:c.addWidget(btn('查看发布包结果',self.original,'result'))
        if i==1:
            def nz():
                self.edits['weight_tele'].set(0)
                self.groups.button(2).click()
            c.addWidget(btn('停用缺失的远震',nz))
        if i==3:
            c.addWidget(btn('会宁双节面复算',self.huining,'play','go'))
            c.addWidget(btn('编辑建库参数',self.editgreen,'model'))
            c.addWidget(btn('预览格林函数',self.edits['pathg'].preview,'result'))
            c.addWidget(btn('EXE 波形对照',self.check43,'result'))
            def update_ids(*a):
                building=self.edits['_build'].read()!=0
                for k,w in self.edits.items():
                    if k not in ['_build','_inp']:w.setEnabled(not building)
            self.edits['_build'].parts[0].currentIndexChanged.connect(update_ids)
            update_ids()
        if i==4:
            c.addWidget(btn('鲁甸定深预设',self.smallcfs))
            c.addWidget(btn('导入 INI',self.importini,'folder'))
        c.addWidget(btn('恢复默认',self.reset,'redo'));c.addWidget(btn('检查输入',self.check,'check','go'));self.go(1)
    @safe
    def original(self):
        f=Path(self.config()[str(self.i)])/('result_jointNZshan.mat' if self.i==1 else 'result_jointwenchuannew.mat')
        if not f.exists():raise ValueError('未找到发布包自带的结果文件 '+f.name)
        self.showdata(readmat(f),NAMES[self.i]+'   /   作者发布包自带结果   ·   '+f.name)
    @safe
    def check43(self):
        from green import Check43
        Check43(self).exec()
    @safe
    def editgreen(self):
        from grn_editor import Builder
        f=self.edits['_inp'];src=resolve(self.config()['3'],f.read())
        if not src or not src.is_file():raise ValueError('请先选择建库模板，恢复默认可使用随包 offshore 参数。')
        if Builder(f,src).exec() and not self.edits['_build'].read():self.edits['_build'].set(1)
    def static(self):
        for k,w in self.edits.items():
            if k.startswith('weight_'):w.set(int(k in ('weight_static_gnss','weight_insar')))
        self.groups.button(2).click()
    def reset(self):
        for k,val in defaults(self.i).items():self.edits[k].set(val)
    def values(self):return {k:w.read() for k,w in self.edits.items()}
    @safe
    def check(self):
        warning=validate(self.i,self.values(),self.config()[str(self.i)])
        if warning:
            QMessageBox.warning(self,'输入检查',warning);return
        if self.i==3 and self.edits['_build'].read()==2:
            from spgrn import helpers
            helpers(self.config()['boxed'])
        QMessageBox.information(self,'输入检查','参数与必需路径通过基础检查。数据内容、矩阵维度与格林函数匹配关系由原程序在计算时进一步检查。')
    def smallcfs(self):
        self.reset();self.setini(ROOT/'samples/cfs.ini');self.edits['_action'].set(9);self.groups.button(0).click()
    @safe
    def importini(self):
        f=QFileDialog.getOpenFileName(self,'读取配置','','INI (*.ini)')[0]
        if not f:return
        self.setini(f)
    def setini(self,f):
        cfg=ini(f)
        for sec in cfg.sections():
            for k,v in cfg[sec].items():
                if k in self.edits:self.edits[k].set(int(v.lower()=='true') if v.lower() in ('true','false') else v)
    def monitor(self):
        w,l=panel(True,'card',20,14);self.state=label('等待计算','sub')
        self.stopbutton=btn('停止计算',self.stop,'stop','danger');self.stopbutton.setEnabled(False)
        l.addWidget(row(self.state,None,btn('历史任务',self.history,'folder'),btn('任务文件夹',self.jobfolder,'folder'),self.stopbutton))
        self.prog=QProgressBar();self.prog.setRange(0,100);self.prog.setValue(0);self.prog.setTextVisible(False);l.addWidget(self.prog)
        self.log=QPlainTextEdit();self.log.setObjectName('log');self.log.setReadOnly(True);self.log.setPlaceholderText('计算时会显示原程序的进度与诊断信息。');l.addWidget(self.log,1)
        l.addWidget(label('每次计算保存在独立文件夹内。可重新打开参数、结果和日志。停止操作只针对本次启动的计算。','hint',True));return w
    def prefs(self):
        w,l=panel(True,'card',22,13);l.addWidget(row(label('本地计算环境','sub'),None,btn('原程序下载页',lambda:QDesktopServices.openUrl(QUrl('https://pku-geophysics-source.group/htmls/models.html')),'export')))
        l.addWidget(label('反演调用本机 MATLAB。应力计算调用带有 PyGRNwang 的 Python 环境。选择已解压且来源可信的程序目录。查看示例无需计算引擎。','hint',True))
        self.env={}
        found=discover()
        for k,title in [('matlab','MATLAB 可执行文件'),('python','DynCFS 的 Python'),('dest','计算保存目录')]+([('boxed','Boxedwine 环境')] if 'boxed' in found else [])+[(str(i),v) for i,v in enumerate(NAMES)]:
            editor=Selection(self,k,self.settings.value(k,found[k]),'file' if k in ('matlab','python') else 'dir',True);self.env[k]=editor
            text=label(title);text.setFixedWidth(173);l.addWidget(row(text,(editor,1)))
            if k.isdigit():l.addWidget(label('                                        '+PACK[int(k)]+'    /    '+ENTRY[int(k)],'small'))
        l.addWidget(row(btn('自动查找',self.detect,'redo'),btn('载入原程序 ZIP',self.installzip,'folder'),None,btn('保存设置',self.storesettings,'save','go')));l.addStretch()
        return scroll(w)
    def config(self):return {k:w.read() for k,w in self.env.items()}
    @safe
    def installzip(self):
        import zipfile,tempfile
        path=QFileDialog.getOpenFileName(self,'选择从作者网站下载的 ZIP 程序包','','压缩包 (*.zip)')[0]
        if not path:return
        with zipfile.ZipFile(path) as z:
            names=z.namelist()
            hits=[(i,k) for i,entry in enumerate(ENTRY) for k in names if k==entry or k.endswith('/'+entry)]
            if len(hits)!=1:raise ValueError('无法唯一识别入口文件。IDS 原包请先解压 RAR 再选目录。')
            i,key=hits[0]
            if len(names)>20000 or sum(x.file_size for x in z.infolist())>3*1024**3:raise ValueError('压缩包大小异常，请核对程序来源。')
            if QMessageBox.question(self,'导入原程序','将解压 '+NAMES[i]+' 并将它设为计算程序。请确认这是来自作者的可信原包。')!=QMessageBox.StandardButton.Yes:return
            base=Path.home()/'RuptureStudio'/'engines';base.mkdir(exist_ok=True,parents=True)
            dest=Path(tempfile.mkdtemp(dir=base,prefix=MODULES[i]+'-'))
            for member in names:
                normalized=member.replace(chr(92),'/')
                if ':' in normalized or normalized.startswith('/') or '..' in normalized.split('/'):raise ValueError('压缩包中的路径无效')
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:z.extractall(dest)
            finally:QApplication.restoreOverrideCursor()
            folder=dest/key[:-len(ENTRY[i])]
            if not (folder/ENTRY[i]).is_file():raise ValueError('未找到程序入口')
            self.env[str(i)].set(str(folder))
            self.settings.setValue(str(i),str(folder));self.statusBar().showMessage('已导入 '+NAMES[i],6000)
    def detect(self):
        for k,v in discover().items():
            if v and k in self.env:self.env[k].set(v)
    def storesettings(self):
        for k,v in self.config().items():self.settings.setValue(k,v)
        self.settings.sync();self.statusBar().showMessage('已保存计算环境',4500)
    @safe
    def huining(self):
        if self.i!=3 or (self.job and self.job.isRunning()):return
        from hncase import CaseDialog
        dialog=CaseDialog(self)
        option=dialog.exec()
        if not option:return
        case=Path(dialog.folder.text()).absolute()
        spectral=dialog.method.currentIndex()==2
        self.hnpack=case if spectral else case.parent/'会宁实测联动'
        i=1+dialog.plane.currentIndex()
        if option==2:
            self.showdata(readmat(case/f'plane{i}.mat'),f'会宁   /   节面 {i}')
            return
        cfg=self.config()
        if spectral:
            if not cfg['dest']:raise ValueError('请设置计算保存目录。')
            self.launch_task(dict(_hn_case=str(case),_spectral=True,_build=0,inMt=i),cfg)
            return
        if not cfg['dest'] or not Path(cfg['matlab']).is_file() or not (Path(cfg['3'])/'ids_data.m').is_file():
            raise ValueError('请在计算环境中指定保存目录、MATLAB 和 IDS 原程序目录。')
        self.launch_task(dict(_hn_case=str(case),_previous=bool(dialog.method.currentIndex()),_build=0,inMt=i,pathg=str(Path(dialog.lib.text()).absolute())),cfg)
    @safe
    def start(self):
        if self.job and self.job.isRunning():return
        cfg=self.config();p=self.values()
        if not cfg['dest']:raise ValueError('请指定保存任务的目录')
        if not p.get('_build') and not Path(cfg['matlab' if self.i!=4 else 'python']).is_file():raise ValueError('请先在计算环境中指定计算程序')
        warning=validate(self.i,p,cfg[str(self.i)])
        if warning:
            if QMessageBox.warning(self,'旧库数值异常',warning+'仍用旧库复现历史结果？',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        if self.i==4 and not p['_library'] and p['_action'] in (0,1,4,5):raise ValueError('请指定已有应力库，或者选择先建库或全流程。')
        if p.get('_build'):
            from spgrn import helpers,Input
            if p['_build']==2:helpers(cfg['boxed'])
            m=Input(resolve(cfg['3'],p['_inp'])).check()
            prompt=self.edits['_build'].parts[0].currentText()+f'\n共 {len(m.depths)} 个深度、{m.nr} 个距离点。时域库约 {m.size/1e6:,.1f} MB，另需频谱文件空间。\n默认完整模型建议预留 12 GB 以上，计算可能需要较长时间。继续计算？'
            if QMessageBox.question(self,'IDS 建库',prompt)!=QMessageBox.StandardButton.Yes:return
        if self.i==4 and p['_action'] in (2,3,6,7,8,9) and not (p['_action']==9 and p['grn_obs_depth_range']=='[4.5, 5.5]' and p['grn_delta_source_depth']=='1' and p['grn_dist_range']=='[0.25, 80.25]'):
            if QMessageBox.question(self,'核对计算量','应力建库可能需要很大存储空间。已核对进程数、采样范围和磁盘余量，继续计算？')!=QMessageBox.StandardButton.Yes:return
        self.launch_task(p,cfg)
    def launch_task(self,p,cfg):
        self.storesettings();self.jobdir=d=create_job(cfg['dest'],self.i);self.log.clear();self.go(2)
        self.job=Task(self.i,p,cfg,d);self.job.message.connect(self.log.appendPlainText);self.job.ended.connect(self.done)
        self.state.setText(NAMES[self.i]+'   ·   计算中');self.prog.setRange(0,0)
        self.runbutton.setEnabled(False);self.stopbutton.setEnabled(True);self.mode.setEnabled(False);self.job.start()
    def stop(self):
        if self.job:self.job.stop();self.state.setText('正在停止…')
    @safe
    def done(self,ok,msg):
        self.runbutton.setEnabled(True);self.stopbutton.setEnabled(False);self.mode.setEnabled(True);self.prog.setRange(0,100);self.prog.setValue(100 if ok else 0)
        self.state.setText(msg[:48]);self.log.appendPlainText(msg)
        if not ok:return
        if self.job.i==3 and self.job.p['_build']:
            self.edits['pathg'].set(str(self.jobdir/'green_func'));self.edits['_build'].set(0)
            self.log.appendPlainText('已将新建的格林函数目录填回 IDS 输入。');return
        if self.job.i==4 and self.job.p['_action'] in (2,6):self.edits['_library'].set(str(self.jobdir/'out'));self.log.appendPlainText('已将本次任务的 out 目录填入已有计算目录。');return
        self.result(self.jobdir,self.job.i)
    def closeEvent(self,e):
        if self.job and self.job.isRunning():
            self.go(2);e.ignore();return
        self.viewer.stop();super().closeEvent(e)
    def result(self,d,i):
        r=readmat(d/'answer.mat') if i!=4 else read_cfs(d/'out/results',d/'case.ini')
        if i==3 and str(r.get('tag',''))=='front':
            self.showdata(r,f"会宁   /   节面 {int(r['plane'])}   /   "+d.name)
            self.log.appendPlainText('已保存 plane1.mat 和 plane2.mat。可用“读取结果”查看另一节面。')
        else:self.showdata(r,'本机计算   /   '+d.name)
    def showdata(self,r,t):
        self.viewer.load(r,t);self.go(0);self.bridgeinfo.setText(t)
        actual=hnforward.supports(r)
        spectral=str(r.get('physicalMode',''))=='sh30'
        self.hninfo.setText(('用网格 Vs30 估计水平分量的浅层响应，检验时在原始 SAC 之外施加。' if spectral else '实测检验请选已完成的计算目录。')+'使用 12 个 MPI 进程。仅供复算和情景对比，外部台站预测误差仍大。')
        self.hnmode.setVisible(actual);self.hnmode.setCurrentIndex(1 if actual else 0)
        self.hnreview.setVisible(actual);self.updatebridge()
    def jobfolder(self):
        p=self.jobdir or Path(self.config()['dest']);p.mkdir(parents=True,exist_ok=True);launch(p)
    @safe
    def history(self):
        p=QFileDialog.getExistingDirectory(self,'打开任务目录',self.config()['dest'])
        if p:self.restore(Path(p)/'project.json')
    @safe
    def save(self):
        p=QFileDialog.getSaveFileName(self,'保存当前计算参数',NAMES[self.i]+'.rupture','震源工坊 (*.rupture)')[0]
        if p:writejson(p,{'module':self.i,'params':self.values()})
    @safe
    def open(self):
        path=QFileDialog.getOpenFileName(self,'打开工程或任务参数','','震源工坊 (*.rupture project.json)')[0]
        if path:self.restore(Path(path))
    def restore(self,path):
        if self.job and self.job.isRunning():raise ValueError('当前任务正在计算')
        data=json.loads(path.read_text(encoding='utf8'));i=data['module']
        if type(i)!=int or i not in range(5):raise ValueError('未知程序版本')
        self.mode.setCurrentIndex(i)
        self.reset()
        for k,v in data['params'].items():
            if k in self.edits:self.edits[k].set(v)
        self.go(1);d=path.parent
        if path.name=='project.json':
            self.jobdir=d;self.state.setText(d.name)
            if (d/'run.log').exists():self.log.setPlainText((d/'run.log').read_text(encoding='utf8',errors='replace')[-80000:])
            if (d/'answer.mat').is_file() or any((d/'out/results').rglob('*.csv')):self.result(d,i)
            elif i==3 and (d/'green_func/GreenInfo.dat').is_file():
                self.edits['pathg'].set(str(d/'green_func'));self.edits['_build'].set(0)
            else:self.go(2)
    @safe
    def read(self):
        path=QFileDialog.getOpenFileName(self,'打开结果文件','','数据 (*.mat *.csv *.npy *.dat *.txt)')[0]
        if path:
            f=Path(path)
            if f.suffix.lower()=='.mat' and readmat(f,['slip','invResult']).get('slip') is not None:
                r=readmat(f)
                label='已打开'
                if 'idsMomentRate' in r:
                    label=('会宁约束试算' if str(r.get('tag',''))=='front' else 'IDS 结果')+'   /   '+str(r.get('Event',''))
                self.showdata(r,label+'   /   '+f.name)
            else:Inspect(f.name,f,self).exec()
    @safe
    def sample(self,kind):
        if not (self.job and self.job.isRunning()):
            self.mode.setCurrentIndex({'ids':3,'cfs':4}.get(kind,0))
        if kind=='ids':self.showdata(readmat(ROOT/'samples/ids.mat'),'IDS   /   2011-03-11  15:15 JST   ·   Mac 原生库复算')
        elif kind=='cfs':self.showdata(read_cfs(ROOT/'samples/cfs',ROOT/'samples/cfs.ini'),'DynCFS  ·  鲁甸算例   /   5 km 定深静态应力   ·   简化采样')
        else:self.showdata(readmat(ROOT/'samples'/(kind+'.mat')),'2026 随包数据   /   '+('运动学联合反演' if kind=='kinematic' else '静态联合反演')+'   ·   本机复算')
    def linker(self):
        w,l=panel(True,'card',26,18);l.addWidget(label('从破裂过程到三维波场','title'));self.bridgeinfo=label('','green');l.addWidget(self.bridgeinfo)
        l.addWidget(label('选用当前查看的 2026 运动学或 IDS 结果。按子断层逐时转换为六分量矩率。静态反演没有时间过程，无法直接驱动波场。','hint',True))
        for num,name,explain in [('01','震源位置','以震中为原点，WGS84 局部切平面，X 向东、Y 向北，深度向下为正。'),('02','滑移和时间','2026 使用滑动方向系数，IDS 使用节面滑动角与子断层时程。复算滑移与矩率，再核对 NetCDF 回读值。'),('03','正演模型','会宁实测工程使用 144 个台站、一维分层弹性介质和平坦自由地表。未加地形、衰减和本站响应。通用示例使用均匀介质和三个示范点。')]:
            c,b=panel(True,'quiet',15,7);b.addWidget(label(num+'    '+name,'sub'));b.addWidget(label(explain,'hint',True));l.addWidget(c)
        self.h=QDoubleSpinBox();self.h.setRange(100,20000);self.h.setValue(3000);self.h.setSuffix(' m')
        self.tail=QDoubleSpinBox();self.tail.setRange(0,5000);self.tail.setValue(25);self.tail.setSuffix(' s')
        self.genericgrid=row(label('网格间距'),self.h,label('震源结束后延长'),self.tail,None)
        l.addWidget(self.genericgrid)
        self.hnmode=QComboBox()
        self.hnmode.addItems(['通用示例  ·  3 个示范点','会宁  ·  144 个台站  /  750 m  /  61 s','会宁  ·  144 个台站  /  1 km  /  61 s'])
        self.hnmode.currentIndexChanged.connect(self.updatebridge)
        self.hnreview=btn('检验正演与实测',self.reviewrun,'result')
        l.addWidget(row((self.hnmode,1),self.hnreview))
        self.hninfo=label('使用 12 个 MPI 进程。实测检验请选已完成的计算目录。仅供会宁复算和情景对比，外部台站预测误差仍大。','hint',True)
        l.addWidget(self.hninfo)
        l.addWidget(row(btn('打开空白正演窗口',lambda:self.cg()),None,btn('导出计算文件',lambda:self.bridge(False),'export'),btn('传入 CGFD3D',lambda:self.bridge(True),'cube','go')))
        self.converted=label('','hint',True);l.addWidget(self.converted);l.addStretch();return scroll(w)
    def updatebridge(self):
        active=self.hnmode.currentIndex()>0
        self.genericgrid.setVisible(not active)
        self.hnreview.setEnabled(active);self.hninfo.setVisible(active)
        self.converted.clear()
    @safe
    def reviewrun(self):
        from hnreview import Review
        from hncase import locate_case
        pack=getattr(self,'hnpack',locate_case().parent/'会宁实测联动')
        if str(self.viewer.r.get('physicalMode',''))=='sh30' and not (pack/'observed.npz').is_file():
            pack=locate_case('会宁振幅复算')
        if not (pack/'observed.npz').is_file():
            path=QFileDialog.getExistingDirectory(self,'选择已解压的“会宁实测联动”目录')
            if not path:return
            pack=Path(path)
        dest=QFileDialog.getExistingDirectory(self,'选择当前会宁节面的正演计算目录，内含 case.json 和 output')
        if dest:
            review=Review(self,Path(dest),self.viewer.r,pack)
            self.hnpack=pack
            review.exec()
    @safe
    def bridge(self,show):
        history(self.viewer.r)
        if show:d=Path(self.config()['dest']).expanduser().absolute()/('CGFD3D_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        else:
            p=QFileDialog.getExistingDirectory(self,'选择保存位置，将创建独立工程子目录')
            if not p:return
            d=Path(p)/('CGFD3D_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        if self.hnmode.currentIndex():
            step=750 if self.hnmode.currentIndex()==1 else 1000
            rep=hnforward.project(self.viewer.r,d,hnforward.receiver_file(getattr(self, 'hnpack', None)),step)
        else:
            rep=forward(self.viewer.r,d,self.h.value(),self.tail.value())
        self.converted.setText(f"已写入 {rep['sources']} 个活动子断层，网格 "+' × '.join(map(str,rep['geometry']))+'。工程保存在 '+str(d))
        if show:self.cg(d)
        else:launch(d)
    def cg(self,d=None):
        from desk import Desk
        win=Desk();self.childrenCG.append(win)
        if d:win.readraw(d/'case.json')
        win.show();win.raise_()

