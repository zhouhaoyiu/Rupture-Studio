"""CGFD3D project format and calculation inputs (all paths relative to run directory)."""
import json, math, re, os, tempfile
from pathlib import Path
import numpy as np

def example():
    return dict(format='CGFD3D-Desk/1', name='山丘波场模拟', nx=80, ny=80, nz=60, dx=100,
        terrain='hill', elevation=None, height=200, sigma=1200, vp=3000, vs=2000, density=1500,
        dt=0.008, steps=250, px=2, py=2, absorb=10, stride=10, sample=2, section=True,
        sx=35, sy=35, sz=12, freq=2, delay=0.5, kind='force',
        force=[0,0,1e10], moment=[1e14,-1e14,0,0,0,0],
        stations=[['r1',45,43,0],['r2',26,54,0],['r3',52,26,0],['r4',28,29,3]])
def dump(path,data):
    path=Path(path)
    buf=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=path.parent,delete=False) as f:
        f.write(buf)
    os.replace(f.name,path)

def validate(p):
    def require(t,msg):
        if not t: raise ValueError(msg)
    if isinstance(p,dict):p.setdefault('elevation',None)
    if isinstance(p,dict):p.setdefault('section',False)
    require(isinstance(p,dict) and type(p['section'])==bool,'请检查切片开关。')
    require(isinstance(p,dict) and p.keys()==example().keys() and p['format']==example()['format'],'请选择界面保存的 .cgfd 工程文件。')
    require(type(p['name'])==str and 0<len(p['name'].strip())<=64,'工程名称应为 1 到 64 个字符。')
    require(p['terrain'] in ('flat','hill','csv') and p['kind'] in ('force','moment'),'地形或震源类型错误。')
    def number(x):return type(x) in (int,float) and math.isfinite(x) and abs(x)<=1e30
    for k in 'nx ny nz px py absorb steps stride sample sx sy sz'.split():
        require(type(p[k])==int, f'{k} 需要整数。')
    for k in 'dx height sigma vp vs density dt freq delay'.split():
        require(number(p[k]) and 0<p[k]<=1e7,f'{k} 需要有效的正数。')
    nx,ny,nz,a=p['nx'],p['ny'],p['nz'],p['absorb']
    require(4<=a<=100 and min(nx,ny,nz)>=24 and min(nx,ny)>2*a+8 and nz>a+8,'请增大网格点数或减少吸收层，内部至少留 9 个网格点。')
    if p['terrain']=='csv':
        z=np.asarray(p['elevation'],float)
        require(z.shape==(ny,nx) and np.all(np.isfinite(z)),'地形行数须等于 Y 点数，列数须等于 X 点数，且无缺测值。')
        require(z.min()>-(nz-1)*p['dx'] and z.max()<=1e5,'地形应高于模型底面，高程单位为米。')
    elif p['elevation'] is not None:raise ValueError('地形数据与类型不匹配。')
    require(nx*ny*nz<=500_000_000 and nx*ny<=10_000_000,'超过桌面版规模限制，请缩小网格。')
    require(1<=p['px']<=nx//8 and 1<=p['py']<=ny//8 and p['px']*p['py']<=1024 and
            min((nx-2*a)//p['px'],(ny-2*a)//p['py'])>=6,'MPI 划分过密，请减少进程数。')
    require(1<=p['stride']<=p['steps']<=2_000_000 and 1<=p['sample']<=min(nx,ny)//max(p['px'],p['py']),'请检查步数和快照采样间隔。')
    require(p['vp']**2>4*p['vs']**2/3,'各向同性弹性介质需满足 Vp² > 4Vs² / 3。')
    require(p['dx']>=1e-4 and p['sigma']>=1e-4,'网格间距或标准差过小。')
    require(1e-8<=p['dt']<=100 and p['freq']*p['dt']<0.5,'请减小时间步长，采样频率须高于两倍主频。')
    require(p['delay']<p['steps']*p['dt'],'震源延迟需小于模拟时长。')
    require(2<=2*p['delay']/p['dt']<=2_000_000,'震源时程过短或过长。')
    require(type(p['stations'])==list and 1<=len(p['stations'])<=10000,'请设置 1 至 10000 个台站。')
    def point(x,y,z,tag):
        require(all(type(v)==int for v in [x,y,z]) and a<=x<nx-a and a<=y<ny-a and 0<=z<nz-a,
                f'{tag} 应位于内部网格。X 为 {a}–{nx-a-1}，Y 为 {a}–{ny-a-1}，深度为 0–{nz-a-1}。')
    point(p['sx'],p['sy'],p['sz'],'震源')
    names=set()
    for row in p['stations']:
        require(type(row)==list and len(row)==4,'台站表应包含名称、X、Y、深度。')
        name=row[0]
        require(isinstance(name,str) and re.fullmatch('[a-zA-Z0-9_-]{1,16}',name),'台站名限 1 到 16 位英文字母、数字、下划线或短横线。')
        require(name.lower() not in names,'台站名称重复，请检查 '+name)
        names.add(name.lower())
        point(*row[1:],name)
    for k,n in [('force',3),('moment',6)]:
        require(type(p[k])==list and len(p[k])==n and all(number(v) for v in p[k]),'请检查震源分量。')
    require(any(p[p['kind']]),'震源各分量不能全为零。')
    return p
def load(path):
    return validate(json.loads(Path(path).read_text(encoding='utf-8-sig')))
def surface(p,i,j):
    if p['terrain']=='csv':
        z=np.asarray(p['elevation'],float)
        u=np.clip(i,0,p['nx']-1)
        v=np.clip(j,0,p['ny']-1)
        x,y=np.asarray(u,int),np.asarray(v,int)
        X,Y=np.minimum(x+1,p['nx']-1),np.minimum(y+1,p['ny']-1)
        return (1-v+y)*((1-u+x)*z[y,x]+(u-x)*z[y,X])+(v-y)*((1-u+x)*z[Y,x]+(u-x)*z[Y,X])
    if p['terrain']=='flat': return np.zeros_like(i+j,dtype=float)
    return p['height']*np.exp(-0.5*((i-(p['nx']//2-1))**2+(j-(p['ny']//2-1))**2)*(p['dx']/p['sigma'])**2)
def prepare(p,folder):
    validate(p)
    d=Path(folder)
    d.mkdir(exist_ok=False,parents=True)
    (d/'output').mkdir()
    (d/'scratch').mkdir()
    dump(d/'project.cgfd',p)
    nx,ny,nz,h=p['nx'],p['ny'],p['nz'],p['dx']
    if p['terrain']!='flat':
        # CGFD3D requires three ghost nodes at both lateral edges and at the bottom.
        n=nz+2
        i,j=np.meshgrid(np.arange(-3,nx+3),np.arange(-3,ny+3))
        with (d/'terrain.gdlay').open('w',encoding='ascii',newline='\n') as f:
            f.write(f'2\n{n}\n1\n{nx+6} {ny+6}\n')
            for z in (-n*h+np.zeros_like(i),surface(p,i,j)):
                np.savetxt(f,np.column_stack((i.ravel()*h,j.ravel()*h,z.ravel())),fmt='%.8f')
        grid={'layer_interp':dict(in_grid_layer_file='./terrain.gdlay',refine_factor=[1]*3,
                                   horizontal_start_index=[3,3],vertical_last_to_top=0)}
    else:
        # "inteval" is the spelling understood by this solver.
        grid={'cartesian':dict(origin=[0,0,-(nz-1)*h],inteval=[h]*3)}
    medium=dict(type='elastic_iso',equivalent_medium_method='loc')
    if (p['vp'],p['vs'],p['density'])==(3000,2000,1500):
        medium.update(input_way='code',code='md_gen_test_el_iso')
    else:
        medium.update(input_way='infile_layer',infile_layer='./medium.md3lay')
        with (d/'medium.md3lay').open('w',encoding='ascii',newline='\n') as f:
            f.write(f'elastic_isotropic\n2\n5 5 {-nx*h} {-ny*h} {nx*h} {ny*h}\n')
            for z in [(np.max(p['elevation']) if p['terrain']=='csv' else p['height'])+10*h,-(nz+10)*h]:
                f.write((f"{z} {p['density']} 0 1 {p['vp']} 0 1 {p['vs']} 0 1\n")*25)
    kind=1 if p['kind']=='force' else 2
    src=['desk','1',f"0 {2*p['delay']:.12g}",f"{kind} 0","0 1",f"{p['sx']} {p['sy']} {p['sz']}",
         f"0.0 ricker {p['freq']} {p['delay']}",' '.join(map(str,p[p['kind']]))]
    (d/'source.src').write_text('\n'.join(src)+'\n',encoding='ascii',newline='\n')
    st=[str(len(p['stations']))]+[f'{s} 0 1 {x} {y} {z}' for s,x,y,z in p['stations']]
    (d/'stations.txt').write_text('\n'.join(st)+'\n',encoding='ascii',newline='\n')
    a={'ablexp':dict(number_of_layers=p['absorb'],ref_vel=p['vp'])}
    q=p['sample']
    conf=dict(number_of_total_grid_points_x=nx,number_of_total_grid_points_y=ny,number_of_total_grid_points_z=nz,
        number_of_mpiprocs_x=p['px'],number_of_mpiprocs_y=p['py'],size_of_time_step=p['dt'],
        number_of_time_steps=p['steps'],check_stability=1,boundary_x_left=a,boundary_x_right=a,
        boundary_y_front=a,boundary_y_back=a,boundary_z_bottom=a,boundary_z_top={'free':'timg'},
        grid_generation_method=grid,is_export_grid=1,grid_export_dir='./output',
        metric_calculation_method={'calculate':1},is_export_metric=1,
        medium=medium,is_export_media=1,media_export_dir='./output',
        in_source_file='./source.src',is_export_source=0,source_export_dir='./output',
        source_spatial_distribution_type='gauss',output_dir='./output',tmp_dir='./scratch',
        in_station_file='./stations.txt',snapshot=[dict(name='surface',grid_index_start=[0,0,nz-1],
        grid_index_count=[(nx+q-1)//q,(ny+q-1)//q,1],grid_index_incre=[q,q,1],time_index_start=0,
        time_index_incre=p['stride'],save_velocity=1,save_stress=0,save_strain=0)],
        check_nan_every_nummber_of_steps=10,output_all=0)
    if p['section']:conf['slice']={'x_index':[p['sx']]}
    dump(d/'case.json',conf)
    return d
