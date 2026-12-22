"""Read unmodified SAC and NetCDF outputs. Keep each file's own time base."""
from pathlib import Path
from threading import RLock
import struct
import numpy as np
from netCDF4 import Dataset
import model

LOCK=RLock()
COMP=('Vx','Vy','Vz')

def read_sac(path):
    with path.open('rb') as f:
        header=f.read(632)
        if len(header)!=632:raise ValueError('SAC 文件头不完整 '+path.name)
        for order in ('<','>'):
            if struct.unpack_from(order+'i',header,304)[0] in (6,7):break
        else:raise ValueError('SAC 文件头版本不支持 '+path.name)
        n=struct.unpack_from(order+'i',header,316)[0]
        dt=struct.unpack_from(order+'f',header,0)[0]
        b=struct.unpack_from(order+'f',header,20)[0]
        if not (1<n<=2_000_001 and 0<dt<1e5 and np.isfinite(b)):raise ValueError('SAC 采样信息异常 '+path.name)
        y=np.fromfile(f,order+'f4',n).astype(float)
        if len(y)!=n or not np.isfinite(y).all():raise ValueError('SAC 数据缺失或含非有限值 '+path.name)
    return b+np.arange(n)*dt,y

def wave(d,sta):
    t=None
    v=[]
    for comp in COMP:
        x,y=read_sac(Path(d)/'output'/f'desk.{sta}.{comp}.sac')
        if t is not None and not np.array_equal(t,x):raise ValueError('三个分量的时间轴不一致。')
        t=x
        v.append(y)
    return t,np.array(v)

def stations(d):
    p=model.load(Path(d)/'project.cgfd')
    return [s[0] for s in p['stations']]

def field(d,comp='Vz',index=None):
    """Assemble MPI subdomains. For big jobs read only the requested frame."""
    d=Path(d)
    p=model.load(d/'project.cgfd')
    q=p['sample']
    ny,nx=(p['ny']+q-1)//q,(p['nx']+q-1)//q
    nt=p['steps']//p['stride']+1
    count=nt if index is None else 1
    if nx*ny*count>60_000_000:raise ValueError('一次读取超过 6000 万个点，请选择单帧。')
    a=np.full((count,ny,nx),np.nan,dtype='f4')
    mask=np.zeros((ny,nx),bool)
    tt=None
    files=sorted((d/'output').glob('surface_px*_py*.nc'))
    if len(files)!=p['px']*p['py']:raise ValueError('地表快照分块数量不符。')
    for path in files:
        with LOCK, Dataset(path) as f:
            v=f[comp]
            if len(v.shape)!=4 or v.shape[0:2]!=(nt,1):raise ValueError('地表快照长度异常。')
            t=f['time'][:]
            if len(t)!=nt or not np.all(np.diff(t)>0) or not np.isfinite(t).all() or np.ma.is_masked(t):
                raise ValueError('快照时间记录缺损。')
            if tt is not None and not np.array_equal(tt,t):raise ValueError('快照分块的时间轴不一致。')
            tt=np.asarray(t)
            x,y,_=map(int,f.first_index_to_snapshot_output)
            h,w=v.shape[-2:]
            if x<0 or y<0 or y+h>ny or x+w>nx or mask[y:y+h,x:x+w].any():
                raise ValueError('快照分块越界或重叠。')
            mask[y:y+h,x:x+w]=True
            frames=slice(None) if index is None else slice(index,index+1)
            data=v[frames,0,:,:]
            if np.ma.is_masked(data):raise ValueError('快照分块有缺测值。')
            a[:,y:y+h,x:x+w]=data
    if not mask.all() or not np.isfinite(a).all():raise ValueError('地表快照缺损或含非有限值。')
    return tt,a

def check(d):
    p=model.load(Path(d)/'project.cgfd')
    vmax=0.
    for sta in stations(d):
        x,v=wave(d,sta)
        if len(x)!=p['steps']+1 or not np.isclose(x[1]-x[0],p['dt'],rtol=1e-5,atol=0):
            raise ValueError(f'{sta} 的采样率或点数不符。')
        vmax=max(vmax,float(abs(v).max()))
    peak=0.
    for comp in COMP:
        t,initial=field(d,comp,0)
        peak=max(peak,float(abs(initial).max()))
        field(d,comp,len(t)-1)
    if vmax==0: raise ValueError('台站速度全为零，请检查时窗和震源。')
    if max(vmax,peak)>p['vs']:
        raise ValueError('速度峰值大于介质 S 波速度，结果异常。请核对震源量级、稳定性和求解器版本。')
    return dict(sac_components=len(p['stations'])*3,sac_npts=len(x),max_station_abs_m_s=vmax,
                first_surface_abs_m_s=peak,snapshots=len(t),first_snapshot_s=float(t[0]),
                checks='SAC velocity samples and first/last surface frames only')
