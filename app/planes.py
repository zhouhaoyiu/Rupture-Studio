"""Read a requested physical section by MPI metadata, including fixed global indices."""
from pathlib import Path
import numpy as np
from netCDF4 import Dataset
from results import LOCK
from tiles import stem
import re
from assets import subdomain

def geometry(q,name):
    sizes={a:q['number_of_total_grid_points_'+b] for a,b in zip('ijk','xyz')}
    snap=next((v for v in q.get('snapshot',[]) if v['name']==name),None)
    if snap:
        for a,s,n,h in zip('ijk',snap['grid_index_start'],snap['grid_index_count'],snap['grid_index_incre']):
            sizes[a]=n if n>0 else (sizes[a]-1-s)//h+1
    return sizes,snap

def meta(path):
    with LOCK,Dataset(path) as ds:
        keys=[k for k,v in ds.variables.items() if len(v.shape)>=2 and all(a in ('time','i','j','k') for a in v.dimensions)]
        if not keys:raise ValueError('文件没有可绘制的空间变量。')
        v=ds[keys[0]]
        return keys,dict(zip(v.dimensions,v.shape))

def plane(files,q,key,cut,level,frame,coords):
    name=stem(files[0])
    size,snap=geometry(q,name)
    data=stamp=None
    for path in files:
        with LOCK,Dataset(path) as ds:
            v=ds.variables[key]
            dims=v.dimensions
            shape=dict(zip(dims,v.shape))
            axes=[a for a in dims if a not in (cut,'time')]
            if len(axes)!=2:raise ValueError('所选结果没有二维切面。')
            if data is None:
                ny,nx=[size[x] for x in axes]
                if min(ny,nx)<1 or nx*ny>20000000:raise ValueError('切面尺寸过大或无效，可查看原始分块。')
                data=np.full((ny,nx),np.nan)
            if 'time' in dims:
                t=float(ds['time'][frame])
                if stamp is not None and t!=stamp:raise ValueError('分块帧时间不一致。')
                stamp=t
            org=dict.fromkeys('ijk',0)
            offset=org.copy()
            count=size.copy()
            if name.startswith('w3d_'):
                topo=tuple(map(int,re.match(r'w3d_(\d+)_(\d+)_it',path.name).groups()))
                start,counts=subdomain(q,*topo)
                org.update(zip('ijk',start))
                count.update(zip('ijk',counts))
                offset=dict.fromkeys('ijk',3)
            elif snap:
                org.update(zip('ijk',map(int,ds.first_index_to_snapshot_output)))
                count.update({a:n for a,n in shape.items() if a in size})
            elif name.startswith('slice'):
                topo=tuple(map(int,ds.coords_of_mpi_topo))
                coord=coords.get(topo)
                if coord:
                    with Dataset(coord) as c:
                        org.update(zip('ijk',map(int,c.global_index_of_first_physical_points)))
                        count.update(zip('ijk',map(int,c.count_of_physical_points)))
                else:
                    # A plane contains every physical point of the two free axes, no ghosts.
                    # Along each free axis sum preceding full strips in MPI topology order.
                    for a in axes:
                        if a=='k':continue
                        dim='ij'.index(a)
                        strips={}
                        for f in files:
                            with Dataset(f) as sl:
                                pos=int(sl.coords_of_mpi_topo[dim])
                                strips[pos]=sl[key].shape[dims.index(a)]
                        if sorted(strips)!=list(range(q['number_of_mpiprocs_'+'xy'[dim]])) or sum(strips.values())!=size[a]:
                            raise ValueError('切片缺少分块。请检查导出目录。')
                        org[a]=sum(strips[i] for i in range(topo[dim]))
                        count[a]=strips[topo[dim]]
            else:
                org.update(zip('ijk',map(int,ds.global_index_of_first_physical_points)))
                if name=='PG_V_A_D':
                    count.update(zip('ij',map(int,ds.count_index_of_physical_points)))
                    offset.update({a:(shape[a]-count[a])//2 for a in axes})
                else:
                    offset.update(zip('ijk',map(int,ds.local_index_of_first_physical_points)))
                    count.update(zip('ijk',map(int,ds.count_of_physical_points)))
            if cut and not org[cut]<=level<org[cut]+count[cut]:continue
            idx=[frame if a=='time' else level-org[a]+offset[a] if a==cut else slice(offset[a],offset[a]+count[a]) for a in dims]
            sub=np.ma.asarray(v[tuple(idx)])
            y,x=[org[a] for a in axes]
            h,w=[count[a] for a in axes]
            if x<0 or y<0 or x+w>nx or y+h>ny or sub.shape!=(h,w) or np.isfinite(data[y:y+h,x:x+w]).any():
                raise ValueError('分块范围错误或重叠。')
            if np.ma.is_masked(sub) or not np.isfinite(sub).all():raise ValueError('分块有无效值。')
            data[y:y+h,x:x+w]=sub
    if data is None or not np.isfinite(data).all():raise ValueError('分块缺失，未拼成完整切面。')
    return data,axes,stamp
