"""Flat elastic CGFD3D reconstruction for the fixed Huining event."""
import json, csv, math, hashlib
from pathlib import Path
import numpy as np
from netCDF4 import Dataset
from dataio import enu, history, vec, compare
from fields import ROOT
from assets import tensor, RATE, layers, stations
import native
from results import read_sac

def supports(r):
    return (str(r.get('tag',''))=='front' and str(r.get('Dname',''))=='20261214051319'
        and all(k in r for k in ['mm','loca','earth','epi','idsMomentRate','faultCenter','holdout']))

def receiver_file(pack=None):
    """Find the station table in a locally supplied event package."""
    from hncase import locate_case, SPECTRUM
    roots = ([Path(pack)] if pack else []) + [
        locate_case(SPECTRUM), locate_case().parent/'会宁实测联动'
    ]
    for root in roots:
        path = root/'receiver.csv'
        if path.is_file():
            return path
    raise ValueError('请先选择含 receiver.csv 的会宁复算包。公开版不附台站表。')

def read_receivers(r,path):
    a=[(str(name).strip(),'HN',float(b),float(l),'fit') for name,(b,l) in zip(vec(r['mm']),r['loca'])]
    if len(a)!=20:raise ValueError('会宁事件需要原 20 个 HN 站')
    if path:
        raw = Path(path).read_bytes()
        # A CSV may have been checked out with either CRLF or LF line endings.
        normalized = raw.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
        if hashlib.sha256(normalized).hexdigest() != 'deab780af08aef44dacd614326a69fc3b5acd505223a56a1d29117dfa892350c':
            raise ValueError('会宁台站表与复算包不匹配，请检查 receiver.csv。')
        rows = list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
        if [v['station'] for v in rows[:20]] != [v[0] for v in a]:
            raise ValueError('会宁反演站与台站表顺序不一致。')
        a.extend((v['station'],v['kind'],float(v['lat']),float(v['lon']),v['group']) for v in rows[20:])
    if len(set(row[0] for row in a))!=len(a):raise ValueError('台站重复')
    return a

def medium(d,earth):
    # Surround the top ghost layers as well as the physical surface.
    m=np.asarray(earth,float)[:,[0,3,1,2]]*1000
    if not np.isfinite(m).all() or m[0,0]!=0 or min(np.diff(m[:,0]))<=0:raise ValueError('介质剖面深度异常')
    rows=[[6000,*m[0,1:]]]
    for j,(z,*vals) in enumerate(m):
        slope=(m[j+1,1:]-m[j,1:])/(m[j+1,0]-z) if j+1<len(m) else [0,0,0]
        rows.append([-z,*[f'{x:.12g} {g:.12g} 1' for x,g in zip(vals,slope)]])
    txt=layers(dict(recipe='elastic_isotropic',layout=[-200000,-200000,100000,100000],layers=rows),'elastic_iso')['layer']
    (d/'medium.md3lay').write_text(txt,encoding='ascii')

def discrete_source(r,d,origin,h,nz,dt):
    slip,angles,coeff,fac,err=history(r)
    fc=r['faultCenter'];active=np.flatnonzero(np.any(coeff!=0,axis=(1,2)))
    if len(angles)!=1 or len(active)==0 or float(r['srate'])!=2:raise ValueError('检查会宁子断层参数与采样率')
    a=coeff[:,:,0]*fac[:,None]*.5
    end=np.flatnonzero(np.any(a!=0,axis=0))[-1]+1
    a=a[active,:end]
    if a.min()<0 or not np.isfinite(a).all():raise ValueError('滑移增量不满足非负约束')
    x,y=enu(fc[active,0],fc[active,1],vec(r['epi']))
    depth=fc[active,2]*1000
    xyz=np.c_[(x-origin[0])/h,(y-origin[1])/h,nz-1-depth/h]
    if xyz[:,2].max()>nz-1:raise ValueError('子断层在地面以上')
    # CGFD3D point injection uses the nearest node. Split onto eight nodes explicitly.
    indices=np.floor(xyz).astype(int); frac=xyz-indices
    grid={}
    for j in range(len(active)):
        for step in np.ndindex(2,2,2):
            weight=float(np.prod(np.where(step,frac[j],1-frac[j])))
            if weight>0:
                pos=tuple(indices[j]+step)
                grid[pos]=grid.get(pos,0)+weight*a[j]
    coords=np.array(list(grid),dtype=int)
    hist=np.array(list(grid.values()))
    err['moment_by_sample']=compare(hist.sum(0),a.sum(0))
    err['centroid']=compare(np.einsum('ni,nj->ij',coords,hist),np.einsum('ni,nj->ij',xyz,a))
    # Unit-area Hann pulses at 0.5 s intervals plus an explicit 0.5 s time origin offset.
    step=dt/2; t=np.arange(round(((end-1)*.5+1)/step)+1)*step
    u=(t[None,:]-.5*np.arange(end)[:,None])
    kernel=np.where((u>0)&(u<1),1-np.cos(2*np.pi*u),0.)
    rate=np.einsum('ij,jk->ik',hist,kernel)
    e=tensor(*r['fault']);target=float(r['Moment'])
    with Dataset(d/'distributed.nc','w',format='NETCDF3_64BIT_OFFSET') as nc:
        nc.location_is_axis=np.int32(0);nc.z_is_depth=np.int32(0);nc.origin_delay_s=.5
        nc.createDimension('number',len(grid));nc.createDimension('time',len(t))
        v=nc.createVariable('time','f4',('time',));v[:]=t;v.units='s'
        for col,key in enumerate('xyz'):
            v=nc.createVariable(key,'f4',('number',));v[:]=coords[:,col]
        for k,v in zip(RATE,e):
            q=nc.createVariable(k,'f4',('number','time'));q[:]=rate*v;q.units='N m/s'
    with Dataset(d/'distributed.nc') as nc:
        P=np.stack([np.asarray(nc[k][:],float) for k in RATE],axis=-1)
        w=np.ones(len(t));w[1:-1:2]=4;w[2:-1:2]=2;w*=dt/6
        I=np.einsum('ntc,t->c',P,w)
        err['tensor_integrated']=compare(I,e*target)
        err['tensor_each']=compare(np.einsum('ntc,t->nc',P,w),hist.sum(1)[:,None]*e)
    if max(err.values())>1e-6:raise ValueError('检查子断层矩率与输入地震矩')
    np.savetxt(d/'sources.csv',np.c_[active+1,fc[active,:5],x,y,depth,slip[active,-1],a.sum(1)],delimiter=',',header='subfault,lat,lon,depth_km,strike,dip,east_m,north_m,depth_m,slip_m,moment_Nm',comments='')
    return dict(sources=len(active),nodes=len(grid),relative_L2=err,moment_Nm=target,time_shift_s=.5,delay_note='0.5 s of support before each sample. Subtract 0.5 s from solver times to compare to the event.',earth_km_kms_gcm3=r['earth'].tolist())

def project(r,d,extra=None,h=1000):
    if not supports(r):raise ValueError('此设置仅适用于会宁双节面复算结果')
    d=Path(d)
    if d.exists() and any(d.iterdir()):raise ValueError('请使用新目录')
    d.mkdir(parents=True,exist_ok=True)
    (d/'scratch').mkdir(exist_ok=True);(d/'output').mkdir(exist_ok=True)
    a=read_receivers(r,extra)
    x,y=enu(np.array([v[2] for v in a]),np.array([v[3] for v in a]),vec(r['epi']))
    if max(abs(x).max(),abs(y).max())>100000:raise ValueError('台站不在计算范围内')
    if h not in (750,1000):raise ValueError("会宁网格支持 750 m 或 1000 m")
    h=int(h)
    pad=18000//h
    ix,iy=[int(np.floor(min(u)/h))-pad for u in (x,y)]
    nx,ny=[int(12*math.ceil((np.ceil(max(u)/h)-v+1+pad)/12)) for u,v in ((x,ix),(y,iy))]
    nz=1+63000//h
    origin=[ix*h,iy*h,-(nz-1)*h]
    dt=.0625
    summary=discrete_source(r,d,origin,h,nz,dt)
    medium(d,r['earth'])
    q=json.loads((ROOT/'template.json').read_text())
    q.update(number_of_total_grid_points_x=nx,number_of_total_grid_points_y=ny,number_of_total_grid_points_z=nz,
        number_of_mpiprocs_x=3,number_of_mpiprocs_y=4,
        grid_generation_method=dict(cartesian=dict(origin=origin,inteval=[h]*3)),
        medium=dict(type='elastic_iso',input_way='infile_layer',infile_layer='./medium.md3lay',equivalent_medium_method='loc'),
        size_of_time_step=dt,number_of_time_steps=int(61/dt),in_ddsource_file='./distributed.nc',
        ddsource_add_at_point=1,ddsource_nt_per_read=16,time_start=0,slice={'x_index':[-ix]},is_export_metric=0)
    for edge in ('x_left','x_right','y_front','y_back','z_bottom'):
        q['boundary_'+edge]['ablexp']['number_of_layers']=round(10000/h)
    q['snapshot'][0].update(grid_index_start=[0,0,nz-1],grid_index_count=[nx//2,ny//2,1],time_index_incre=int(.5/dt))
    (d/'source.src').write_text(f'huining\n1\n0 1\n1 0\n0 0\n{-ix} {-iy} 12\n0 ricker 2 0.5\n0 0 0\n',encoding='ascii')
    (d/'stations.txt').write_text(stations([(v[0],0,1,float(b/h-ix),float(l/h-iy),0) for v,b,l in zip(a,x,y)],[nx,ny,nz]),encoding='ascii')
    with (d/'receiver.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow('station kind lat lon group east_m north_m'.split())
        writer.writerows([*q0,b,l] for q0,b,l in zip(a,x,y))
    text=json.dumps(q,indent=2);native.native_project(text,d)
    (d/'case.json').write_text(text,encoding='utf-8')
    summary.update(geometry=[nx,ny,nz],plane=int(r['plane']),epi=vec(r['epi']).tolist(),grid_m=h,nstation=len(a),nsteps=q['number_of_time_steps'],medium='1D gradient elastic; flat free surface, no site transfer, no Q')
    summary.update(sac_sample_time='t_event(i) = (i + 1) * dt - 0.5 s, zero-based for cgfd3d_surface_v1')
    (d/'conversion.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    return summary

def from_sac(d,s):
 # drv_rk_curv_col.c records w_end at index it, sacExport1C1R writes B=0.
 # Prepend the zero initial state so sample i corresponds to i*dt.
 from scipy.signal import butter, resample_poly, lfilter
 v=[]
 for c in 'xyz':
  for row in s:
   t,y=read_sac(d/'output'/f"huining.{row['station']}.V{c}.sac")
   if len(t)!=977 or not np.array_equal(t,np.arange(977)/16):raise ValueError('会宁速度记录的时间轴与实测检验方案不一致。')
   v.append(y)
 x=resample_poly(np.pad(np.array(v).T,((1,0),(0,0))),1,8,axis=0)[1:]
 f=np.fft.rfftfreq(512,.5)
 m=(f>.03)&(f<1)
 k=np.zeros(len(f),complex)
 k[m]=(.5-.5*np.cos(np.pi*np.minimum(1,(f[m]-.03)/.04)))/(2j*np.pi*f[m])
 dis=np.fft.irfft(np.fft.rfft(x,512,axis=0)*k[:,None],axis=0)[:120]
 return lfilter(*butter(3,[.08,.45],btype='band'),dis,axis=0)
