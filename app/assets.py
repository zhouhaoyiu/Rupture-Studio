"""CGFD3D native text and distributed source codecs. Coordinates are never silently rescaled."""
import math,re
from pathlib import Path
import numpy as np
from netCDF4 import Dataset
from results import LOCK
from native import lines,validname

WAVES=dict(ricker='雷克',gaussian='高斯',ricker_deriv='雷克导数',gaussian_deriv='高斯导数',bell='钟形',bell_deriv='钟形导数',step='阶跃',delta='脉冲',liuetal2006='刘氏 2006',klauder='克劳德',klauder_blackman='克劳德加窗')
MOM='Mxx Myy Mzz Myz Mxz Mxy'.split()
FORCE='Fx Fy Fz'.split()
RATE=[k+'_rate' for k in MOM]
CIJ=['c'+str(i)+str(j) for i in range(1,7) for j in range(i,7)]
PROPS={'elastic_isotropic':'rho vp vs','elastic_vti_prem':'rho vph vpv vsh vsv eta','elastic_vti_thomsen':'rho vp0 vs0 epsilon delta gamma','elastic_vti_cij':'rho c11 c33 c55 c66 c13','elastic_tti_thomsen':'rho vp0 vs0 epsilon delta gamma azimuth dip','elastic_tti_bond':'rho c11 c33 c55 c66 c13 azimuth dip','elastic_aniso_cij':'rho '+' '.join(CIJ)}
def check(cond,error):
    if not cond:raise ValueError(error)
def number(v,field,kind=float):
    try:
        n=kind(str(v).strip())
        if not math.isfinite(n) or abs(n)>(2147483647 if kind is int else 3.4e38):raise ValueError
        return n
    except Exception:raise ValueError(field+' 需要'+('整数' if kind is int else '有限数值')+'。') from None
def vec(s,n,field,kind=float):
    if isinstance(s,str):s=s.replace(',',' ').replace('，',' ').split()
    if n is not None:check(len(s)==n,f'{field} 需要 {n} 个数值。')
    return [number(x,field,kind) for x in s]
def text(a):return ' '.join(map(str,a))
def name(s):
    check(validname(s) and not re.search(r'[\s#*?<>|"]',s),'名称不可为空，不能包含空格、# 或路径符号。')
    return s
def coord(a,dims,axis,field):
    nums=vec(a,3,field)
    if int(axis)==0:check(all(0<=x<=n-1 for x,n in zip(nums,dims)),field+' 超出网格范围。索引从 0 开始。')
    return nums
def source_fields(c,m):
    return (FORCE if int(c) in (1,3) else [])+((['走向','倾角','滑动角','μ','D','A'] if int(m) else MOM) if int(c) in (2,3) else [])
def source(d,dims):
    mode=d['srcmode']
    event=name(d['event'])
    if mode=='zero':
        check(d['dd']!='off','普通震源关闭时需要分布式震源。')
        return f'{event}\n1\n0 1\n1 0\n0 0\n'+text([x//2 for x in dims])+f"\n{d['t0']} ricker 2 0.5\n0 0 0\n"
    rows=d[mode]
    check(len(rows)>0,'请添加震源。')
    sampled=mode=='series'
    dt=number(d['sdt'] if sampled else d['duration'],'震源时间')
    check(dt>0,'震源时间必须为正。')
    c,m=d['cmp'],d['mechanism']
    n=len(source_fields(c,m))
    vals=d['samples']
    if sampled:
        check(len(vals)%len(rows)==0 and len(vals)//len(rows)>=4,'逐点时程按震源顺序分组，每源采样数应相同并至少有 4 点。')
        nt=len(vals)//len(rows)
    header=[event,str(len(rows)),f'1 {dt} {nt}' if sampled else f'0 {dt}',f'{c} {m}',d['sc']+' '+d['sz']]
    body=[]
    for j,r in enumerate(rows):
        label=f'震源第 {j+1} 行'
        header.append(text(coord(r[:3],dims,d['sc'],label)))
        t=number(r[3],label+'起始时间')
        if sampled:
            body.append(str(t))
            body.extend(text(vec(x,n,label+'时程')) for x in vals[j*nt:(j+1)*nt])
        else:
            w=r[4]
            check(w in WAVES,label+'子波类型不符')
            count=0 if w in ('step','delta') else 4 if w.startswith('klauder') else 1 if w.startswith(('bell','liu')) else 2
            co=vec(r[5],None,label+'子波参数')[:count]
            check(len(co)==count,label+f'子波需要 {count} 个系数。')
            if count in (1,2):check(co[0]>0,label+'频率或宽度必须为正。')
            if count==4:check(co[3]>0 and co[1]!=co[2],label+'请检查扫频参数。')
            body.extend([text([t,w]+co),text(vec(r[6:],n,label+'分量'))])
    return '\n'.join(header+body)+'\n'
def read_source(path):
    it=lines(path)
    ev=next(it)[0]
    n=int(next(it)[0])
    tf=next(it)
    c,m=next(it)[:2]
    axis,depth=next(it)[:2]
    rows=[next(it)[:3] for i in range(n)]
    samples=[]
    mode='series' if tf[0]=='1' else 'analytic'
    for r in rows:
        part=next(it)
        if mode=='analytic':
            check(part[1] in WAVES,'文件中有未识别的子波。')
            r.extend([*part[:2],text(part[2:]),*next(it)])
        else:
            r.append(part[0])
            samples.extend(next(it) for j in range(int(tf[2])))
    return {'srcmode':mode,'event':ev,'sc':axis,'sz':depth,'cmp':c,'mechanism':m,mode:rows,'samples':samples,('duration' if mode=='analytic' else 'sdt'):tf[1]}
def stations(rows,dims):
    out=[str(len(rows))]
    for i,(s,axis,z,*xyz) in enumerate(rows):
        check(str(axis) in ('0','1') and str(z) in ('0','1'),'台站坐标标记错误。')
        out.append(text([name(s),axis,z]+coord(xyz,dims,axis,f'台站 {i+1}')))
    return '\n'.join(out)+'\n'
def read_stations(path):
    it=lines(path)
    return [next(it)[:6] for i in range(int(next(it)[0]))]
def layers(d,typ):
    label=d['recipe']
    fields=PROPS[label].split()
    check(typ=='elastic_aniso' or (typ=='elastic_vti' and label.startswith('elastic_vti')) or (typ in ('elastic_iso','viscoelastic_iso') and label=='elastic_isotropic'),'层参数格式与传播介质不匹配。TTI 和 21 刚度请选一般各向异性。')
    rows=d['layers']
    check(len(rows),'请先添加一层介质。')
    x,y,h,dy=vec(d['layout'],4,'层模型覆盖范围')
    check(h>0 and dy>0,'横向间距应为正数。')
    # Flat layers sampled on a 5 by 5 lattice. Each property has value, gradient and exponent.
    def render(key,n,values):
        out=[key,str(len(rows)),text([5,5,x,y,h,dy])]
        last=math.inf
        for i,(r,cols) in enumerate(zip(rows,values)):
            z=number(r[0],'层顶高程')
            check(z<last,'层顶高程应从上到下递减。')
            last=z
            a=[z]
            for col in cols:
                p=vec(str(col),None,'分层参数')
                check(len(p) in (1,3),'层参数填单值，或用空格分隔基值、梯度和幂次。')
                a.extend(p if len(p)==3 else p+[0,1])
            check(len(a)==3*n+1,'介质列数不符。')
            out.extend([text(a)]*25)
        return '\n'.join(out)+'\n'
    for r in rows:
        check(float(str(r[1]).split()[0])>0,'密度必须为正。')
        if label=='elastic_isotropic':
            vp,vs=[float(str(a).split()[0]) for a in r[2:4]]
            check(vs>0 and vp>math.sqrt(4/3)*vs,'各向同性层要求 Vs > 0 且 Vp² > 4Vs² / 3。')
    a={'layer':render(label,len(fields),[r[1:1+len(fields)] for r in rows])}
    if typ=='viscoelastic_iso':
        for i,k in enumerate(('Qp','Qs')):
            check(all(float(str(r[4+i]).split()[0])>0 for r in rows),'Qp 和 Qs 必须为正。')
            a[k]=render('one_component',1,[[r[4+i]] for r in rows])
    return a

def tensor(strike,dip,rake):
    # X east, Y north, Z up. Aki-Richards convention as mapped by src_t.c angle2moment.
    s,d,r=np.deg2rad([strike,dip,rake])
    u=np.array([np.sin(s),np.cos(s),0.])
    v=np.array([np.cos(s)*np.cos(d),-np.sin(s)*np.cos(d),-np.sin(d)])
    normal=np.cross(v,u)
    slip=u*np.cos(r)-v*np.sin(r)
    a=np.outer(slip,normal)+np.outer(normal,slip)
    return a[[0,1,2,1,0,0],[0,1,2,2,2,1]]

def fault(d,q,dims):
    dt=number(d['dddt'],'子断层采样间隔')
    rows=d['fault']
    check(dt>0 and rows,'请添加子断层并设置正采样间隔。')
    pts=[]
    stop=0
    for i,r in enumerate(rows):
        a=vec(r,11,'子断层第 '+str(i+1)+' 行')
        coord(a[:3],dims,d['dc'],'子断层')
        x,y,z,s,dip,rake,mu,slip,area,delay,rise=a
        check(0<=dip<=90 and mu>0 and area>0 and delay>=0 and rise>=2*dt,'请检查倾角、剪切模量、面积和破裂延迟，上升时间至少为两个采样间隔。')
        stop=max(stop,delay+rise)
        pts.append(a)
    nt=max(4,math.ceil(stop/dt)+2)
    return dict(points=pts,nt=nt,dt=dt,t0=q['time_start'],axis=int(d['dc']),depth=int(d['dz']))
def write_dd(p,path):
    n=len(p['points'])
    t=np.arange(p['nt'])*p['dt']
    with LOCK,Dataset(path,'w',format='NETCDF3_64BIT_OFFSET') as ds:
        ds.location_is_axis=np.int32(p['axis'])
        ds.z_is_depth=np.int32(p['depth'])
        ds.createDimension('number',n)
        ds.createDimension('time',len(t))
        ds.createVariable('time','f4',('time',))[:]=t+p['t0']
        for j,k in enumerate('xyz'):
            ds.createVariable(k,'f4',('number',))[:]=[a[j] for a in p['points']]
        rate=[ds.createVariable(k,'f4',('number','time')) for k in RATE]
        for i,(_,_,_,s,d,r,mu,slip,area,delay,rise) in enumerate(p['points']):
            u=(t-delay)/rise
            wave=np.where((u>=0)&(u<=1),1-np.cos(2*np.pi*u),0)
            wave/=wave.sum()*p['dt']
            for v,m in zip(rate,tensor(s,d,r)):v[i,:]=m*mu*slip*area*wave

def verify_dd(path,q):
    with LOCK,Dataset(path) as ds:
        for k in ('location_is_axis','z_is_depth'):check(getattr(ds,k,None) in (0,1),'分布式震源缺少 0/1 属性 '+k)
        has=False
        for keys in (FORCE,RATE):
            if any(k in ds.variables for k in keys):
                has=True
                for k in keys:check(k in ds.variables and ds[k].dimensions==('number','time'),'分布式震源需要 '+k+'(number, time)。')
        check(has,'分布式震源需要完整三分量力或六分量矩率。')
        for k in 'xyz':
            check(k in ds.variables and ds[k].dimensions==('number',) and ds[k].size,'缺少分布式震源坐标 '+k)
            v=ds[k][:]
            check(not np.ma.is_masked(v) and np.isfinite(v).all(),'子源坐标无效。')
            if ds.location_is_axis==0:check(v.min()>=0 and v.max()<=q['number_of_total_grid_points_'+k]-1,'子源索引越界 '+k)
        check('time' in ds.variables and ds['time'].dimensions==('time',) and ds['time'].dtype.kind=='f' and ds['time'].dtype.itemsize==4,'分布式震源 time 必须为一维 float32，避免原程序读错内存。')
        t=ds['time'][:]
        check(len(t)>=4 and not np.ma.is_masked(t) and np.isfinite(t).all() and (np.diff(t)>0).all(),'分布式震源时间轴至少需要 4 个递增样点。')
        tolerance=2*np.finfo('f4').eps*max(abs(float(t[0])),abs(float(t[-1])),1.)
        check(np.max(abs(t-np.linspace(t[0],t[-1],len(t))))<=tolerance,'当前分布式源插值需要等间隔时间序列。')
        check(t[0]==np.float32(q.get('time_start',0)),'分布式震源首时刻与计算起始时间应相同。')
        for k in FORCE+RATE:
            if k in ds.variables:
                v=ds[k]
                for i in range(0,len(v),max(1,1000000//len(t))):
                    block=v[i:i+max(1,1000000//len(t))]
                    check(not np.ma.is_masked(block) and np.isfinite(block).all(),k+' 含空值或非有限值。')

def subdomain(q,ix,iy):
    """Match the physical and ghost point counts in gd_t.c, including boundary weights."""
    dims=[]
    starts=[]
    for a,pair,pos in [('x',('left','right'),ix),('y',('front','back'),iy)]:
        widths=[]
        for face in pair:
            b=q.get('boundary_'+a+'_'+face,{})
            widths.append(next((b[k]['number_of_layers'] for k in ('cfspml','ablexp') if k in b),0))
        nproc=q.get('number_of_mpiprocs_'+a,1)
        avg,left=divmod(q['number_of_total_grid_points_'+a]+sum(widths),nproc)
        dims.append(avg+int(pos<left)-(widths[0] if pos==0 else 0)-(widths[1] if pos==nproc-1 else 0))
        starts.append(pos*avg+min(pos,left)-widths[0] if pos else 0)
    return starts+[0],dims+[q['number_of_total_grid_points_z']]

def validate_tile(path,typ,q):
    ix,iy=map(int,re.search(r'_px(\d+)_py(\d+)',path.name).groups())
    start,dims=subdomain(q,ix,iy)
    shape=tuple(j+6 for j in reversed(dims))
    with LOCK,Dataset(path) as ds:
        if typ=='coord':keys=list('xyz')
        elif typ=='metric':keys=['jac']+[a+'_'+b for a in ['xi','eta','zeta'] for b in 'xyz']
        else:
            md=q['medium']['type']
            keys=['rho']+(CIJ if md=='elastic_aniso' else ['c11','c13','c33','c55','c66'] if md=='elastic_vti' else ['lambda','mu'])
            vis=q.get('visco_config',{})
            if vis.get('type')=='graves_Qs':keys+=['Qs']
            if vis.get('type')=='gmb':
                keys+=['Qp','Qs']+[k+str(j+1) for j in range(vis['number_of_maxwell']) for k in ['Ylam','Ymu']]
        for k in keys:
            check(k in ds.variables,path.name+' 缺少变量 '+k+'。GMB 导出的介质文件不含全部内部系数，建议从层模型、格点或二进制重建。' if 'Y' in k else path.name+' 缺少 '+k)
            v=ds[k]
            check(v.shape==shape,path.name+f' 尺寸不符，应含外延点 {shape}。')
            if typ!='media':check(v.dtype.kind=='f' and v.dtype.itemsize==4,path.name+' 应为单精度。')
        if 'global_index_of_first_physical_points' in ds.ncattrs():
            check(list(ds.global_index_of_first_physical_points)==start,path.name+' 的全域起点与当前并行分块不一致。')

def validate_grid(path,q):
    g=q['grid_generation_method']['layer_interp']
    with path.open(encoding='utf-8-sig') as stream:
        tokens=(x for line in stream for x in line.split())
        try:
            n=int(next(tokens))-1
            check(n>0,'网格界面数应至少为 2。')
            layers=[int(next(tokens)) for _ in range(n)]
            for _ in range(n):int(next(tokens))
            nx,ny=int(next(tokens)),int(next(tokens))
            for a,N,f,j in zip('xy',[nx,ny],g['refine_factor'],g['horizontal_start_index']):
                avail=(N+1)//(-f) if f<0 else (N-1)*f+1
                off=(j+1)//(-f) if f<0 else (j-1)*f+1
                check(off>=3 and off+q['number_of_total_grid_points_'+a]+3<=avail,'分层网格 '+a.upper()+' 范围不足，请检查起点、细化倍率和两侧外延点。')
            f=g['refine_factor'][2]
            nz=1+sum(x//(-f) if f<0 else x*f for x in layers)
            check(nz>=q['number_of_total_grid_points_z']+3+g['vertical_last_to_top']>=4,'请检查分层网格的垂向范围和顶部偏移。')
        except StopIteration:raise ValueError('网格文件头不完整。') from None

def verify_src(path,q):
    it=lines(path)
    try:
        event=next(it)
        check(event and len(event)==1,'事件名需要在单独一行，不要含空格。')
        name(event[0])
        n=int(next(it)[0]);tf=next(it)
        cmp,mechanism=vec(next(it)[:2],2,'震源分量与机制',int)
        axis,dep=vec(next(it)[:2],2,'震源坐标标记',int)
        check(n>0 and tf[0] in ('0','1') and number(tf[1],'震源时间')>0 and cmp in (1,2,3) and mechanism in (0,1) and axis in (0,1) and dep in (0,1),'请检查常规震源文件头。')
        nt=1 if tf[0]=='0' else int(tf[2])
        check(tf[0]=='0' or nt>=4,'离散时间函数至少应有 4 个点。')
        dims=[q['number_of_total_grid_points_'+a] for a in 'xyz']
        surface=set()
        for j in range(n):
            xyz=coord(next(it)[:3],dims,axis,'常规震源')
            if (dep and xyz[2]==0) or (not dep and not axis and xyz[2]==dims[2]-1):surface.add(j)
        nf=len(source_fields(cmp,mechanism))
        for j in range(n):
            first=next(it)
            number(first[0],'起始时间')
            if tf[0]=='0':
                w=first[1]
                check(w in WAVES,'未识别的子波 '+w)
                if cmp!=2 and j in surface and q.get('source_surface_force_is_strict',1):
                    check(w in ('ricker','gaussian','bell'),'严格地表力仅支持雷克、高斯、钟形子波的导数。')
            for t in range(nt):vec(next(it)[:nf],nf,'常规震源分量')
    except (IndexError,StopIteration):raise ValueError('震源文件不完整，请检查源数、坐标及采样点数。') from None
