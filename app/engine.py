"""Isolated jobs with explicit arguments and a run-local stop channel."""
from pathlib import Path
import subprocess as sp
import os, sys, re, shutil, signal, time, hashlib, json
from datetime import datetime
from PySide6.QtCore import QThread, Signal
import model,results,native

WIN=sys.platform=='win32'
FIXED='cgfd3d_surface_v1'
NATIVE='main_curv_col_el_3d'
ROOT=Path(__file__).resolve().parent
WINDOW={'creationflags':0x08000000} if WIN else {}
def locate():
    if WIN:return '~/CGFD3D-Desk/bin/'+FIXED
    start=Path(sys.executable).resolve() if getattr(sys,'frozen',False) else ROOT
    dirs=[start.parent]
    for p in list(start.parents)[:6]:
        dirs.extend([p/'work'/'engine',p/'engine'])
    for name in (FIXED,NATIVE):
        for directory in dirs:
            if (directory/name).is_file():return str(directory/name)
        found=shutil.which(name)
        if found:return found
    return ''

def env():
    e=os.environ.copy()
    if not WIN:
        e['PATH']=e.get('PATH','')+':/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin'
        for key in list(e):
            if key.startswith(('DYLD_','_PYI_','QT_')):e.pop(key)
    e.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',VECLIB_MAXIMUM_THREADS='1')
    return e

def wsl(cfg,*args):
    prefix=['wsl.exe']
    if cfg['distro'].strip():
        prefix+=['-d',cfg['distro'].strip()]
    return prefix+['--exec',*args]

def output(args,timeout=15):
    p=sp.run(args,capture_output=True,timeout=timeout,env=env(),**WINDOW)
    if p.returncode:
        buf=p.stderr or p.stdout
        msg=buf.decode('utf-16-le' if b'\0' in buf else 'utf-8','replace').strip()
        raise RuntimeError(msg[-800:] or '无法调用求解环境，请检查 MPI 和求解器路径。')
    return p.stdout.decode('utf-8','replace').strip()

def probe(cfg):
    exe=cfg['exe'].strip()
    if not exe: raise ValueError('请指定 CGFD3D 求解器。')
    if WIN:
        # argv only. No interpolation into a shell command.
        check="""import os,sys,shutil,hashlib
x=os.path.expanduser(sys.argv[1])
if not os.path.isabs(x) or not os.path.isfile(x) or not os.access(x,os.X_OK):sys.exit('WSL: CGFD3D executable not found: '+x)
if not shutil.which('mpirun'):sys.exit('WSL: mpirun not found')
print(x)
print(hashlib.sha256(open(x,'rb').read()).hexdigest())"""
        info=output(wsl(cfg,'python3','-c',check,exe),30).splitlines()
        exe,digest=info[-2:]
        version=output(wsl(cfg,'mpirun','--version'))
        mpi='mpirun'
    else:
        f=Path(exe).expanduser()
        if not f.is_file() or not os.access(f,os.X_OK):raise ValueError('找不到可执行的 CGFD3D 程序，请重新选择。')
        exe=str(f.resolve())
        digest=hashlib.sha256(f.read_bytes()).hexdigest()
        mpi=shutil.which('mpirun',path=env()['PATH'])
        if not mpi:raise ValueError('未找到 mpirun，请安装 Open MPI。')
        version=output([mpi,'--version'])
    return dict(solver=exe,sha256=digest,mpi=mpi,version=version.splitlines()[0],distro=cfg['distro'] if WIN else None)

WSL_RUN="""import os, sys, subprocess, time, signal
os.chdir(sys.argv[1])
job=subprocess.Popen(sys.argv[2:],start_new_session=True,env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1'))
while job.poll() is None:
    if os.path.exists('.stop'):
        os.killpg(job.pid,signal.SIGTERM)
        try: job.wait(timeout=6)
        except subprocess.TimeoutExpired: os.killpg(job.pid,signal.SIGKILL)
        sys.exit(130)
    time.sleep(.2)
sys.exit(job.returncode)
"""
def args_for(cfg,info,d,p):
    opts=['--bind-to','none'] if 'open mpi' in info['version'].lower() else []
    args=[info['mpi'],*opts,'-n',str(p['px']*p['py']),info['solver'],'case.json','11']
    if WIN:
        path=output(wsl(cfg,'wslpath','-a','-u',str(d.resolve())))
        return wsl(cfg,'python3','-c',WSL_RUN,path,*args)
    return args

def newdir(root):
    return Path(root).expanduser().resolve()/datetime.now().strftime('run_%Y%m%d_%H%M%S_%f')

class Job(QThread):
    report=Signal(str)
    progress=Signal(int)
    autostep=Signal(str)
    completed=Signal(str,str,str)
    def __init__(self,cfg,p=None,export=False):
        super().__init__()
        self.cfg,self.p,self.export=cfg,p,export
        self.cancelled=False
        self.directory=None
    def run(self):
        state,detail='failed',''
        meta={}
        try:
            if not self.export:
                self.report.emit('正在检查求解器和 MPI …')
                meta=probe(self.cfg)
            if self.p is None:
                state='ready'
                detail=meta['version']+'  ·  '+meta['solver']
                return
            p=self.p
            if self.cancelled:
                state,detail='stopped','已取消'
                return
            d=newdir(self.cfg['root'])
            self.report.emit('正在写入网格、震源和台站 …')
            if 'native' in p:
                native.stage(p,d)
                if 'project' in p:model.dump(d/'studio.cgfdx',p['project'])
                self.directory=d
            else:self.directory=model.prepare(p,d)
            self.report.emit(str(d))
            if self.export:
                state,detail='exported','计算文件已导出'
                return
            if self.cancelled:
                state,detail='stopped','已取消'
                return
            args=args_for(self.cfg,meta,d,p)
            meta.update(status='running',started=datetime.now().astimezone().isoformat(),
                        processes=p['px']*p['py'],solver_arguments=['case.json','11'])
            model.dump(d/'run.json',meta)
            self.report.emit(meta['version']+'   ·   '+str(meta['processes'])+' 进程')
            tic=time.monotonic()
            with (d/'run.log').open('wb') as out, (d/'run.log').open('rb') as rd:
                proc=sp.Popen(args,cwd=d,env=env(),stdout=out,stderr=sp.STDOUT,
                              start_new_session=not WIN,**WINDOW)
                buf=b''
                stop_at=None
                while True:
                    code=proc.poll()
                    data=rd.read(262144)
                    if data:
                        lines=(buf+data).split(b'\n')
                        buf=lines.pop()
                        txt=b'\n'.join(lines).decode('utf8','replace')
                        steps=re.findall(r'-> it=(\d+),',txt)
                        if 'native' in p:
                            for record in re.findall(r'Set (?:nt_total|dt)\s*=\s*[0-9.eE+-]+',txt):
                                self.autostep.emit(record)
                        if steps:self.progress.emit(int(steps[-1]))
                        clean=[x for x in txt.splitlines() if x.strip() and not x.lstrip().startswith(('-> it=','--> ipair=','--> istage=','-> check value nan'))]
                        if clean:self.report.emit('\n'.join(clean[-150:]))
                    if code is not None and not data:break
                    if self.cancelled and code is None:
                        if not stop_at:
                            stop_at=time.monotonic()
                            if WIN:(d/'.stop').touch()
                            else:
                                try:os.killpg(proc.pid,signal.SIGTERM)
                                except ProcessLookupError:pass
                        elif not WIN and time.monotonic()-stop_at>6:
                            try:os.killpg(proc.pid,signal.SIGKILL)
                            except ProcessLookupError:pass
                    if not data:time.sleep(.1)
            meta.update(exit_code=code,elapsed_s=round(time.monotonic()-tic,3))
            if self.cancelled:
                state,detail='stopped','计算已停止，保留已写入的文件。'
            elif code!=0:
                detail=f'求解器退出码为 {code}，请查看运行日志。'
            else:
                if 'native' in p:
                    self.report.emit('正在检查 SAC 记录和 NetCDF 文件头 …')
                    meta['quality']=native.check(d)
                    state,detail='done',f"原生计算完成    {meta['elapsed_s']:.2f} s    ·    {meta['quality']['sac']} 个 SAC    ·    {meta['quality']['netcdf']} 个 NetCDF"
                    return
                self.report.emit('正在检查台站速度及地表首末帧 …')
                meta['quality']=results.check(d)
                state,detail='done',f"计算完成    {meta['elapsed_s']:.2f} s    ·    {len(p['stations'])} 个台站    ·    {meta['quality']['snapshots']} 帧"
        except Exception as err:
            detail=str(err)
        finally:
            if self.directory:
                meta.update(status=state,detail=detail)
                try:model.dump(self.directory/'run.json',meta)
                except Exception as err:state,detail='failed','无法保存运行记录 '+str(err)
            self.completed.emit(state,detail,str(self.directory or ''))
