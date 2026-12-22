"""Join CGFD3D MPI output using the file attributes, never the filename sort order."""
from pathlib import Path
import re,json
import numpy as np
from netCDF4 import Dataset
from results import LOCK
from native import parse

def stem(path):
    return re.sub(r'_px[0-9]+_py[0-9]+.nc$','',path.name)
def assembled(path,key,idx):
    folder=path.parent
    name=stem(path)
    conf=parse((folder.parent/'case.json').read_text(encoding='utf8'))
    size=dict(zip('ijk',[int(conf['number_of_total_grid_points_'+s]) for s in 'xyz']))
    snap=next((v for v in conf.get('snapshot',[]) if v['name']==name),None)
    if snap:
        for axis,start,n,step in zip('ijk',snap['grid_index_start'],snap['grid_index_count'],snap['grid_index_incre']):
            size[axis]=n if n!=-1 else ((size[axis]-1-start)//step+1)
    data=None
    stamp=None
    files=[f for f in folder.glob('*.nc') if stem(f)==name]
    for file in files:
        with LOCK,Dataset(file) as ds:
            v=ds[key]
            axes=[a for i,a in zip(idx,v.dimensions) if isinstance(i,slice)]
            if len(axes)!=2 or not all(a in size for a in axes):raise ValueError('所选变量不是二维空间切面，请关闭拼接。')
            if data is None:
                ny,nx=[size[x] for x in axes]
                if min(ny,nx)<1 or nx*ny>20_000_000:raise ValueError('完整切面过大，请查看单个分块。')
                data=np.full((ny,nx),np.nan,dtype=float)
                seen=np.zeros(data.shape,bool)
            if 'time' in v.dimensions:
                t=float(ds['time'][idx[0]])
                if stamp is not None and stamp!=t:raise ValueError('分块帧时间不一致。')
                stamp=t
            local=list(idx)
            origin=dict.fromkeys('ijk',0)
            offset=dict.fromkeys('ijk',0)
            count=size.copy()
            if snap:
                origin.update(zip('ijk',map(int,ds.first_index_to_snapshot_output)))
                count.update({a:n for a,n in zip(v.dimensions,v.shape) if a in size})
            elif name.startswith('slice'):
                ix,iy=map(int,ds.coords_of_mpi_topo)
                with Dataset(folder/f'coord_px{ix}_py{iy}.nc') as coord:
                    origin.update(zip('ijk',map(int,coord.global_index_of_first_physical_points)))
                    count.update(zip('ijk',map(int,coord.count_of_physical_points)))
            else:
                origin.update(zip('ijk',map(int,ds.global_index_of_first_physical_points)))
                if name=='PG_V_A_D':
                    count.update(zip('ij',map(int,ds.count_index_of_physical_points)))
                    offset.update({a:(v.shape[i]-count[a])//2 for i,a in enumerate(v.dimensions)})
                else:
                    offset.update(zip('ijk',map(int,ds.local_index_of_first_physical_points)))
                    count.update(zip('ijk',map(int,ds.count_of_physical_points)))
            for i,a in enumerate(v.dimensions):
                if a in axes:local[i]=slice(offset[a],offset[a]+count[a])
            y,x=[origin[a] for a in axes]
            h,w=[count[a] for a in axes]
            sub=np.ma.asarray(v[tuple(local)])
            if x<0 or y<0 or x+w>nx or y+h>ny or sub.shape!=(h,w) or seen[y:y+h,x:x+w].any():
                raise ValueError('分块位置不符，无法拼接。')
            if np.ma.is_masked(sub) or not np.isfinite(sub).all():raise ValueError('分块有无效值。')
            data[y:y+h,x:x+w]=sub
            seen[y:y+h,x:x+w]=True
    if data is None or not seen.all():raise ValueError('覆盖不完整，请核对全部 MPI 分块。')
    return data
