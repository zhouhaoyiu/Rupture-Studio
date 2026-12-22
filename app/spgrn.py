"""SPGRN2012 input used by IDS. Relative output paths are generated in a fresh run."""
from pathlib import Path
import math,os,sys,platform,hashlib,shutil
from fields import ROOT
def engine(base):
    if os.name=='nt':
        p=Path(base).parent/'green/spgrn2013.exe'
        if not p.is_file():raise ValueError('请在计算环境指定 IDS 的 Inversion Codes 目录。上级目录需有 green/spgrn2013.exe。')
        return p
    if sys.platform!='darwin' or platform.machine()!='arm64':raise ValueError('当前内置的原生建库工具需要 Apple 芯片 Mac。')
    for p in [ROOT/'spgrn-ids',ROOT.parent/'gf/native/spgrn-ids',ROOT.parent/'Frameworks/spgrn-ids']:
        if p.is_file() and os.access(p,os.X_OK):
            if int(platform.mac_ver()[0].split('.')[0])<26:raise ValueError('内置建库工具需要 macOS 26 或更新版本。可直接选择已建成的库。')
            return p
    raise ValueError('没有找到原生建库程序 spgrn-ids。请使用已编译的 Mac 应用或选择已建成的库。')
def val(x):
    s=str(x).strip().replace('D','E').replace('d','e')
    try:y=float(s)
    except ValueError:raise ValueError('请填写数字，检查 '+s)
    if not math.isfinite(y):raise ValueError('参数中含无效数字')
    return int(y) if y.is_integer() else y
PARAMS=[
 '接收点深度 / km','计算时窗 / s','计算采样间隔 / s','截止频率 / Hz','最大慢度 / (s/km)','抗混叠因子',
 '自重力临界频率 / Hz','自重力临界阶数','球型波 P-SV','环型波 SH',
 '输出时窗 / s','输出采样间隔 / s','起始时间 / s','折合速度 / (km/s)','子波时长 / s','低通阶数','低通截止频率 / Hz',
 '最近距离 / km','最远距离 / km','最小间距 / km','最大间距 / km','物理频散']
BINARY=(8,9,21)
class Input:
    def __init__(self,path):
        clean=[ln.split(b'#')[0].strip() for ln in Path(path).read_bytes().splitlines()]
        it=iter(s.decode('ascii').split() for s in clean if s)
        def take(n):
            a=next(it)
            if len(a)!=n:raise ValueError('参数列数不对，请核对 SPGRN2012 格式。')
            return a
        def row(n):return list(map(val,take(n)))
        try:
            self.values=sum((row(n) for n in (1,2,1,1,1,2,2)),[])
            next(it)
            n=int(take(1)[0]);self.depths=[]
            for i in range(n):
                z,r,key,s=take(4)
                self.depths.append([val(z),val(r)])
            next(it);next(it)
            self.values+=sum((row(n) for n in (2,2,1,2,4)),[])
            n,disp=row(2);self.values.append(disp)
            self.layers=[row(7)[1:] for i in range(int(n))]
            if next(it,None):raise ValueError('地层记录数量与声明不符。')
        except (UnicodeError,StopIteration,IndexError) as exc:raise ValueError('建库输入不完整，请选择 IDS 的 offshore.inp。') from exc
    def check(self):
        p=self.values
        if not 1<=len(self.depths)<=3000 or not 2<=len(self.layers)<=3156:raise ValueError('请检查震源深度数和地层记录数。')
        if any(p[i] not in (0,1) for i in BINARY) or not (p[8] or p[9]):raise ValueError('需选择至少一种波型，开关应为 0 或 1。')
        if p[7]!=int(p[7]) or p[15]!=int(p[15]):raise ValueError('临界阶数、低通阶数应为整数。')
        if min(p[1],p[2],p[3],p[10],p[11],p[13])<=0 or p[10]>p[1] or p[11]<p[2] or p[14]<0:raise ValueError('请检查时窗、采样间隔、折合速度及子波时长。')
        if p[3]>.5/p[2] or p[15]>0 and not 0<p[16]<p[3]:raise ValueError('检查截止频率与采样间隔，启用低通时其截止频率应更低。')
        if p[17]<0 or p[18]<=p[17] or not 0<p[19]<=p[20]:raise ValueError('检查距离范围、最小间距和最大间距。')
        self.nr=1+math.floor(.5+2*(p[18]-p[17])/(p[19]+p[20]))
        self.nt=1+math.floor(.5+p[10]/p[11])
        if not 2<=self.nr<=10001 or not 2<=self.nt<=16384 or p[1]/p[2]>16383:raise ValueError('时间或距离采样点数超出程序范围。')
        self.indexed=len(set(math.floor(z+.5) for z,r in self.depths))<len(self.depths)
        zlast=-1
        for i,(z,r) in enumerate(self.depths):
            if z<=0 or z>=6371 or r<0 or z-zlast<.099999999:raise ValueError(f'请检查第 {i+1} 行。源深度递增且间隔至少 0.1 km，源半径非负。')
            zlast=z
        zlast=-math.inf
        for i,(z,vp,vs,rho,qp,qs) in enumerate(self.layers):
            if z<zlast or z>6371 or not vp>vs>=0 or rho<=0 or min(qp,qs)<0:raise ValueError(f'请检查地层第 {i+1} 行。深度不可递减，需满足 Vp > Vs ≥ 0。')
            zlast=z
        if self.layers[0][0]>min(p[0],self.depths[0][0]) or self.layers[0][0]==zlast:raise ValueError('检查地球模型起点和深度范围。')
        self.size=4*(3+10*(self.nt+2))*self.nr*len(self.depths)
        return self
    def data(self,windows=False):
        self.check();p=self.values
        path=lambda key:"'."+('/'+key+'/').replace('/',chr(92) if windows else '/')+"'"
        out=['# SPGRN2012 / IDS. Parameters based on offshore.inp, R. Wang, GFZ. Written by Rupture Studio.']
        def line(*a):out.append('    '+'   '.join(map(str,a)))
        for i,j in [(0,1),(1,3),(3,4),(4,5),(5,6),(6,8),(8,10)]:line(*p[i:j])
        line(path('spec_func'));line(len(self.depths))
        for j,(z,r) in enumerate(self.depths,1):line(z,r,"'grn_d%d'"%(j if self.indexed else math.floor(z+.5)),1)
        line(path('green_func'));line("'GreenInfo.dat'")
        for i,j in [(10,12),(12,14),(14,15),(15,17),(17,21)]:line(*p[i:j])
        line(len(self.layers),p[21])
        for i,v in enumerate(self.layers,1):line(i,*v)
        return ('\r\n'.join(out)+'\r\n').encode('ascii')
def stage(src,d):
    model=Input(src).check()
    if shutil.disk_usage(d).free<model.size:raise ValueError('剩余空间小于时域库大小，另需预留频谱文件空间。')
    for sub in ('spec_func','green_func'):(d/sub).mkdir(exist_ok=True)
    (d/'offshore.inp').write_bytes(model.data(os.name=='nt'))
    return model
def verify(folder):
    from green import Library
    import numpy as np,json
    model=Input(folder/'offshore.inp').check()
    lib=Library(folder/'green_func')
    if len(lib.dist)!=model.nr or len(lib.depths)!=len(model.depths) or lib.nt!=model.nt or not np.allclose(lib.depths,[x[0] for x in model.depths],rtol=0,atol=.051):raise ValueError('输出与建库输入不匹配。')
    records=[]
    for f in lib.files:
        a=np.memmap(f,dtype='<f4',mode='r',shape=(model.nr,lib.words))
        nonzero=0
        for start in range(0,model.nr,32):
            s=a[start:start+32]
            b=s[:,3:].reshape(len(s),10,lib.nt+2)
            if not np.isfinite(s).all() or (s.view('<i4')[:,[0,2]]!=4).any() or (b.view('<i4')[:,:,[0,-1]]!=4*lib.nt).any():raise ValueError(f.name+' 数值或记录不完整')
            nonzero+=int(np.any(b[:,:,1:-1]!=0,axis=-1).sum())
        if not nonzero:raise ValueError(f.name+' 全部为零')
        with open(f,'rb') as fp:records.append(dict(file=f.name,sha256=hashlib.file_digest(fp,'sha256').hexdigest(),nonzero_traces=nonzero))
    (folder/'manifest.json').write_text(json.dumps(dict(records=records,depths_km=lib.depths,samples=lib.nt,dt_s=lib.dt,distances=model.nr),indent=2))

def original(base):
    p=Path(base).parent/'green/spgrn2013.exe'
    if not p.is_file():raise ValueError('请选择 IDS 的 Inversion Codes 原程序目录，其上级目录需包含 green/spgrn2013.exe。')
    return p

def helpers(root):
    path=Path(root).expanduser()
    exe=path/'app/Boxedwine.app/Contents/Helpers/BoxedwineEngine.app/Contents/MacOS/Boxedwine'
    wine=path/'TinyCore15Wine11.0.zip'
    if not exe.is_file() or not wine.is_file():raise ValueError('请选择含 app/Boxedwine.app 和 TinyCore15Wine11.0.zip 的兼容环境目录。')
    return exe,wine

def boxed(task,folder,base,root,env,log):
    import subprocess,tempfile,time
    exe,wine=helpers(root)
    tmp=Path.home()/'Library/Containers/org.boxedwine.app.runtime/Data/tmp'
    with tempfile.TemporaryDirectory(prefix='rs-ids-',dir=tmp if tmp.is_dir() else folder) as td:
        work=Path(td)
        fs=work/'root';job=fs/'home/username/ids'
        job.mkdir(parents=True)
        for sub in ['green_func','spec_func']:(job/sub).mkdir()
        shutil.copyfile(original(base),job/'spgrn2013.exe')
        local=work/wine.name
        shutil.copyfile(wine,local)
        (job/'offshore.inp').write_bytes(Input(folder/'offshore.inp').data(windows=True))
        (job/'in.txt').write_bytes(b'offshore.inp\r\n')
        cmd=[str(exe),'-root',str(fs),'-zip',str(local),'-w','/home/username/ids','/bin/wine','cmd.exe','/c','spgrn2013.exe < in.txt > stdout.txt']
        with open(folder/'compat.log','wb') as f:
            if task.cancelled:raise RuntimeError('已取消')
            proc=task.process=subprocess.Popen(cmd,cwd=work,stdout=f,stderr=f,env=env,start_new_session=True)
            out=job/'stdout.txt';pos=0
            while True:
                if task.cancelled and proc.poll() is None:
                    task.stop()
                    try:proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
                done=proc.poll() is not None
                if out.is_file():
                    with out.open('rb') as stream:
                        stream.seek(pos);s=stream.read().decode('ascii','replace').replace('\r','');pos=stream.tell()
                    if s:log.write(s);log.flush();task.message.emit(s.strip())
                if done:break
                time.sleep(.4)
        if task.cancelled:raise RuntimeError('已取消')
        if proc.returncode or not out.is_file() or 'End of computations' not in out.read_text(errors='replace'):
            raise RuntimeError('EXE 未正常完成，请检查 run.log 和 compat.log')
        for sub in ['green_func','spec_func']:
            for item in (job/sub).iterdir():
                if item.is_file() and not item.is_symlink():shutil.move(str(item),folder/sub/item.name)
        shutil.copyfile(job/'offshore.inp',folder/'offshore.inp')
        return proc.returncode
