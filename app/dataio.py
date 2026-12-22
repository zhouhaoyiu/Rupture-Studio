import numpy as np
from pathlib import Path
import json,math
from scipy.io import loadmat,whosmat
from fields import ROOT
def readmat(path,only=None):
    out={}
    def add(prefix,fields):
        for k,v in fields.items():
            if k.startswith('__') or k=='None':continue
            key=prefix+k
            if isinstance(v,dict):add('' if k=='invResult' else key+'.',v)
            else:
                try:out[key]=np.asarray(v)
                except ValueError:out[key]=np.asarray(v,dtype=object)
    add('',loadmat(path,simplify_cells=True,variable_names=only))
    if 'grid_RowCol' not in out:
        for k in ['gridpai','grid']:
            if k in out:out['grid_RowCol']=np.atleast_2d(out[k]);break
    for a,b in [('faultall','faultCenter'),('stfsub_out','stfsub'),('substf','stfsub'),('misfta0','misfitAll'),('Mw','mw')]:
        if a in out and b not in out:out[b]=out[a]
    if 'substf' in out and 'slip_model' in out:
        if 'loca' in out:
            out['locasm']=out['loca']
        if all(k in out for k in ['fault','miu','gridsize','srate','locasub','locadep','Moment','slip','stf']):
            sub=out['substf'];n=out['slip'].size
            if sub.ndim==2 and sub.shape[1]==n and out['miu'].size==n and out['fault'].size==3:
                out['faultCenter']=np.c_[out['locasub'][:,:2],vec(out['locadep']),np.tile(vec(out['fault'])[:2],(n,1))]
                out['faultIndex']=np.c_[np.ones(n,int),np.arange(1,n+1)]
                out['miun']=vec(out['miu']);out['Sall']=np.ones(n)
                out['idsMomentRate']=np.sum(sub*(out['miun']/3e10*float(out['srate'])),axis=1)
        if 'ob' in out and 'syn' in out and out['ob'].shape==out['syn'].shape and np.linalg.norm(out['ob']):
            out['misfitAll']=np.array((np.linalg.norm(out['ob']-out['syn'])/np.linalg.norm(out['ob']))**2)
    if 'faultCenter' not in out and 'locasub' in out and 'locadep' in out:
        x=out['locasub']
        if x.ndim==2 and x.shape[0]==out['locadep'].size:out['faultCenter']=np.c_[x[:,:2],out['locadep'].ravel()]
    if 'ob' in out and 'syn' in out and out['ob'].ndim==2 and out['ob'].shape==out['syn'].shape:
        if 'obt' in out and out['obt'].size and 'ob_tele' not in out:
            n=view2(out['obt']).shape[1]
            nt=int(float(out.get('leng',len(out['ob'])))*float(out.get('s1',1)))
            for k in ['ob','syn']:out[k+'_tele']=out[k][:nt,:n]
        if 'locaw' in out and out['locaw'].size:
            n=np.atleast_2d(out['locaw']).shape[0]
            for k in ['ob','syn']:out[k+'_wphase']=out[k][:,-n:]
    return out
def readfile(path,only=None):
    path=Path(path)
    if path.suffix.lower()=='.mat':return readmat(path,only)
    if path.suffix.lower()=='.npy':return {path.stem:np.load(path,allow_pickle=False,mmap_mode='r')}
    return {path.stem:np.loadtxt(path,delimiter=',' if path.suffix.lower()=='.csv' else None)}
def view2(a):
    a=np.asarray(a)
    return a.reshape(a.shape[0] if a.ndim else 1,-1,order='F') if a.size else np.empty((0,0))
def vec(a):return np.asarray(a).ravel(order='F')
def enu(lat,lon,epi):
    # WGS84 projection onto the tangent plane through the epicentre at height zero.
    def xyz(b,l):
        b,l=np.deg2rad(b),np.deg2rad(l)
        e=6.6943799901413165e-3
        r=6378137./np.sqrt(1-e*np.sin(b)**2)
        return np.array([r*np.cos(b)*np.cos(l),r*np.cos(b)*np.sin(l),r*(1-e)*np.sin(b)])
    b,l=np.deg2rad(epi[:2])
    x,y,z=xyz(lat,lon)-xyz(*epi[:2])[:,None]
    return -np.sin(l)*x+np.cos(l)*y,-np.sin(b)*(np.cos(l)*x+np.sin(l)*y)+np.cos(b)*z
def compare(a,b):
    if np.shape(a)!=np.shape(b) or not np.all(np.isfinite(a)) or not np.all(np.isfinite(b)):raise ValueError('结果尺寸不一致或含有无效数值')
    return float(np.linalg.norm(a-b)/max(1e-30,np.linalg.norm(b)))
def history(r):
    if 'idsMomentRate' in r:
        # Author's final slip from substf and the actual elastic moment from Slip_Info.
        x=r['substf'].T
        per_m=3e16*np.prod(r['gridsize'])
        srate=float(r['srate'])
        if srate<=0 or per_m<=0 or np.min(x)<0:raise ValueError('IDS 采样率、网格或滑移增量异常')
        s=np.cumsum(x,axis=1)/per_m
        fac=vec(r['miu'])/3e10*srate
        err=dict(slip=compare(s[:,-1],vec(r['slip'])),stf=compare(x.sum(0),vec(r['stf'])),
                 moment=compare(np.array([r['idsMomentRate'].sum()/srate]),np.atleast_1d(r['Moment'])))
        model=r['slip_model']
        err['geometry']=compare(model[:,[0,1,2,5,6]],r['faultCenter'])
        err['rake']=compare(model[:,7],np.full(len(x),vec(r['fault'])[2]))
        if max(err.values())>1e-7:raise ValueError('IDS 滑移、断层或矩率复算不符，已阻止导出。')
        return s,np.atleast_1d(vec(r['fault'])[2]),x[:,:,None],fac,err

    if not all(k in r and r[k].size for k in 'stf X miun Sall faultCenter fault varAngle srate gridsize slip slipx slipy'.split()) or r.get('isStatic',0):
        raise ValueError('需要 2026 运动学或 IDS 时程结果，静态滑移缺少破裂时间过程。')
    n=len(r['faultCenter']);nt=r['stf'].size
    raw=view2(r['X'])
    if nt<2 or raw.shape[0]!=n*nt or raw.shape[1] not in (1,2):raise ValueError('子断层与时间维度不一致')
    coeff=raw.reshape(n,nt,-1)
    angles=float(vec(r['fault'])[2])+(vec(r['varAngle']).astype(float) if raw.shape[1]==2 else np.array([0.]))
    a=np.deg2rad(angles)
    components=coeff@np.c_[np.cos(a),np.sin(a)]
    per_m=3e16*np.prod(r['gridsize'])
    slip=np.cumsum(components,axis=1)/per_m
    scalar=np.linalg.norm(slip,axis=2)
    factor=vec(r['miun'])*vec(r['Sall'])/3e10*float(r['srate'])
    stf=(factor[:,None]*np.linalg.norm(components,axis=2)).sum(axis=0)
    err=dict(slip=compare(scalar[:,-1],vec(r['slip'])),slip_vector=compare(slip[:,-1],np.c_[vec(r['slipx']),vec(r['slipy'])]),stf=compare(stf,vec(r['stf'])))
    if max(err.values())>1e-7:raise ValueError('滑移或矩率复算未通过，已阻止导出。'+str(err))
    return scalar,angles,coeff,factor,err

def forward(r,d,h=3000.,tail=25.):
    from assets import tensor,RATE
    from netCDF4 import Dataset
    import native
    d=Path(d)
    if not (100<=h<=20000 and 0<=tail<=5000):raise ValueError('网格间距应为 100 至 20000 米，延长时长应为 0 至 5000 秒')
    slip,angles,coeff,fac,err=history(r)
    fc=r['faultCenter']
    x,y=enu(fc[:,0],fc[:,1],vec(r['epi']))
    z=fc[:,2]*1000.
    if z.min()<0 or not np.isfinite(fc).all() or np.min(fac)<=0:raise ValueError('检查子断层深度、面积和剪切模量')
    active=np.flatnonzero(np.any(coeff!=0,axis=(1,2)))
    if not len(active):raise ValueError('未找到活动子断层')
    if 'idsMomentRate' in r:
        last=int(np.flatnonzero(np.any(coeff!=0,axis=(0,2)))[-1])
        coeff=coeff[:,:last+1]
    total=coeff.shape[1]
    dt=1./float(r['srate'])
    rate=np.stack([(coeff[i]@np.array([tensor(fc[i,3],fc[i,4],a) for a in angles]))*fac[i] for i in active])
    if not np.isfinite(rate).all() or np.max(abs(rate))>np.finfo(np.float32).max:raise ValueError('无效矩率')
    rate=np.pad(rate,((0,0),(0,3),(0,0)))
    q=json.loads((ROOT/'template.json').read_text())
    x0,y0=[int(np.floor(min(v.min(),0)/h))-16 for v in (x,y)]
    nx,ny=[max(48,2*math.ceil((math.ceil(max(0,v.max())/h)-a+17)/2)) for a,v in [(x0,x),(y0,y)]]
    nz=max(40,int(np.ceil(z.max()/h))+19)
    step=min(h/15000.,dt/4)
    nstep=int(math.ceil(((total+2)*dt+tail)/step))
    for k,v in zip('xyz',[nx,ny,nz]):q['number_of_total_grid_points_'+k]=v
    q.update(grid_generation_method=dict(cartesian=dict(origin=[x0*h,y0*h,-(nz-1)*h],inteval=[h]*3)),
        size_of_time_step=step,number_of_time_steps=nstep,in_ddsource_file='./distributed.nc',ddsource_add_at_point=1,ddsource_nt_per_read=min(40,total+3),time_start=0,slice={'x_index':[-x0]})
    q['snapshot'][0].update(grid_index_start=[0,0,nz-1],grid_index_count=[nx//2,ny//2,1],time_index_incre=max(1,round(dt/step)))
    d.mkdir(parents=True,exist_ok=True)
    if any(d.iterdir()):raise ValueError('请使用空目录，避免覆盖已有工程')
    for folder in ['output','scratch']:(d/folder).mkdir()
    (d/'stations.txt').write_text(f'3\nEPI 0 1 {-x0} {-y0} 0\nEAST 0 1 {5-x0} {-y0} 0\nNORTH 0 1 {-x0} {5-y0} 0\n',encoding='ascii')
    tag='ids2020' if 'idsMomentRate' in r else 'joint26'
    (d/'source.src').write_text(f'{tag}\n1\n0 1\n1 0\n0 0\n{-x0} {-y0} 12\n0 ricker 2 0.5\n0 0 0\n',encoding='ascii')
    with Dataset(d/'distributed.nc','w',format='NETCDF3_64BIT_OFFSET') as nc:
        nc.location_is_axis=np.int32(1);nc.z_is_depth=np.int32(1)
        nc.createDimension('number',len(active));nc.createDimension('time',total+3)
        t=nc.createVariable('time','f4',('time',));t[:]=np.arange(total+3)*dt;t.units='s'
        for k,v in zip('xyz',[x,y,z]):
            pos=nc.createVariable(k,'f4',('number',));pos[:]=v[active];pos.units='m'
        for j,k in enumerate(RATE):
            u=nc.createVariable(k,'f4',('number','time'));u[:]=rate[:,:,j];u.units='N m/s'
    with Dataset(d/'distributed.nc') as nc:
        err['tensor_f32']=compare(np.stack([np.asarray(nc[k][:]) for k in RATE],axis=2),rate)
    if err['tensor_f32']>1e-6:raise ValueError('NetCDF 矩率回读不一致')
    text=json.dumps(q,indent=2)
    native.native_project(text,d)
    (d/'case.json').write_text(text,encoding='utf8')
    np.savetxt(d/'sources.csv',np.c_[active+1,fc[active,:5],x[active],y[active],z[active],slip[active,-1]],delimiter=',',header='subfault_1based,lat,lon,depth_km,strike,dip,east_m,north_m,depth_m,slip_m',comments='')
    report=dict(input=tag,relative_L2=err,axes='WGS84 tangent east north up, input positive depth in m',epicentre=vec(r['epi']).tolist(),sample_interval=dt,geometry=[nx,ny,nz],nsteps=nstep,sources=len(active),nsub=len(fc),medium='CGFD3D md_gen_test_el_iso',rate='N m/s, 3 trailing zero samples')
    (d/'conversion.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    return report
