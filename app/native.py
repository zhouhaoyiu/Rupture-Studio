"""Native CGFD3D configuration. Preserve the source verbatim and stage a private run."""
import json,math,re,shutil,tempfile
from pathlib import Path
import model,results
import numpy as np
from netCDF4 import Dataset

OUT=('output_dir','grid_export_dir','media_export_dir','source_export_dir')
def pairs(seq):
    data={}
    for key,value in seq:
        # The upstream example repeats a disabled "#size_of_time_step".
        if key in data and not key.startswith('#'):
            raise ValueError('JSON 重复定义参数 '+key)
        data[key]=value
    return data
def parse(text):
    def reject(x):raise ValueError('非法 JSON 数值 '+x)
    try:
        q=json.loads(text.lstrip('\ufeff'),object_pairs_hook=pairs,parse_constant=reject)
    except json.JSONDecodeError as e:
        raise ValueError(f'JSON 第 {e.lineno} 行、第 {e.colno} 列有语法错误。请先展开脚本中的变量。')
    if not isinstance(q,dict):raise ValueError('主参数文件应为 JSON 对象。')
    return q
def validname(s):
    return isinstance(s,str) and 0<len(s.encode('utf8'))<180 and not re.search(r'[/\\:\x00-\x1f]',s) and s not in ('.','..')
def lines(path):
    with path.open(encoding='utf-8-sig') as f:
        for line in f:
            val=line.partition('#')[0].strip()
            if val:yield val.split()

def native_project(text,root):
    q=parse(text)
    def need(v,key):
        if not v:raise ValueError('请检查原生参数 '+key)
    def integer(v):return type(v)==int and v>0
    def positive(v):return type(v) in (int,float) and math.isfinite(v) and v>0
    dims={}
    for s in 'xyz':
        key='number_of_total_grid_points_'+s
        need(integer(q.get(key)),key)
        dims['n'+s]=q[key]
    for s in 'xy':
        key='number_of_mpiprocs_'+s
        need(integer(q.get(key,1)),key)
        dims['p'+s]=q.get(key,1)
    dt=q.get('size_of_time_step',-1)
    n=q.get('number_of_time_steps',-1)
    window=q.get('time_window_length',-1)
    need(positive(window) or (positive(dt) and integer(n)),'time_window_length 或 size_of_time_step 与 number_of_time_steps')
    if not integer(n):n=max(1,int(window/dt+.5)) if positive(dt) else 0
    geo=q.get('grid_generation_method',{})
    need(len([x for x in ('cartesian','import','layer_interp') if x in geo])==1,'grid_generation_method')
    if 'cartesian' in geo:
        grid=geo['cartesian']
        need(len(grid.get('origin',[]))==3 and len(grid.get('inteval',[]))==3 and all(map(positive,grid['inteval'])),'cartesian.origin 和 inteval（按原程序拼写）')
    need(q.get('medium',{}).get('input_way') in ('code','import','infile_layer','infile_grid','binfile'),'medium.input_way')
    need(q['medium'].get('type') in ['elastic_iso','elastic_vti','elastic_aniso','acoustic_iso','viscoelastic_iso'],'medium.type')
    for key in ('in_source_file','in_station_file'):
        need(q.get(key),key)
    for kind in ('snapshot','receiver_line'):
        names=set()
        for block in q.get(kind,[]):
            name=block.get('name')
            need(validname(name) and name not in names,kind+'.name')
            names.add(name)
            for key in ('grid_index_start','grid_index_incre'):
                need(len(block.get(key,[]))==3 and all(type(i)==int for i in block[key]),kind+'.'+key)
            if kind=='snapshot':
                need(len(block.get('grid_index_count',[]))==3 and all(integer(i) or i==-1 for i in block['grid_index_count']),kind+'.grid_index_count')
                need(all(map(integer,block['grid_index_incre'])) and integer(block.get('time_index_incre')),kind+'.time_index_incre / grid_index_incre')
            else:need(integer(block.get('grid_index_count')),kind+'.grid_index_count')
    need(Path(root).is_dir(),'输入文件基准目录')
    return dict(native=text,base=str(Path(root).resolve()),name='原生 JSON',dt=dt,steps=n,**dims)

def stage(p,d,only_check=False):
    if p.get('made'):
        from assets import write_dd
        with tempfile.TemporaryDirectory() as tmp:
            paths={}
            for j,(name,value) in enumerate(p['made'].items()):
                if not name.startswith('@desk/'):raise ValueError('工程中的生成文件标识无效。')
                path=Path(tmp)/str(j)
                if isinstance(value,dict):write_dd(value,path)
                else:path.write_text(value,encoding='utf8',newline='\n')
                paths[name]=path
            return _stage(p,d,only_check,paths)
    return _stage(p,d,only_check,{})
def _stage(p,d,only_check,paths):
    import assets
    q=parse(p['native'])
    base=Path(p['base'])
    if not only_check:
        d.mkdir(parents=True,exist_ok=False)
        for folder in ['output','scratch','inputs']:(d/folder).mkdir()
        (d/'original.json').write_text(p['native'],encoding='utf8',newline='\n')
    files=[]
    def inp(part,key,to,folder=False):
        val=part.get(key)
        if not val:raise ValueError('缺少输入路径 '+key)
        path=paths.get(val) or (base/Path(val).expanduser()).resolve()
        if val.startswith('@desk/') and val not in paths:raise ValueError('请重新载入基础模型或选择文件。')
        if folder:
            if not path.is_dir():raise ValueError('找不到输入目录 '+str(path))
            matches=sorted(path.glob(to+'_px*_py*.nc'))
            expected={f'{to}_px{x}_py{y}.nc' for x in range(p['px']) for y in range(p['py'])}
            missing=expected-set(f.name for f in matches)
            if missing:raise ValueError('缺少分块 '+sorted(missing)[0])
            if not matches:raise ValueError('未找到 '+to+' 的 NetCDF 分块。')
            for file in matches:
                if file.is_file() and file.name in expected:
                    assets.validate_tile(file,to,q)
                    files.append((file,'inputs/'+file.name))
            part[key]='./inputs'
            return
        if not path.is_file():raise ValueError(f'找不到 {key} 文件 {path}。请检查基准目录。')
        files.append((path,'inputs/'+to))
        part[key]='./inputs/'+to
        return path
    src=inp(q,'in_source_file','event.src')
    sta=inp(q,'in_station_file','receivers.station')
    assets.verify_src(src,q)
    event=next(lines(src),[''])[0]
    if not validname(event):raise ValueError('请检查震源文件的事件名。')
    st=lines(sta)
    n=int(next(st)[0])
    if n<0:raise ValueError('台站数不能为负。')
    seen=set()
    for j in range(n):
        rec=next(st,[])
        if len(rec)<6 or not validname(rec[0]) or rec[0] in seen:raise ValueError(f'请检查台站文件中的第 {j+1} 站。')
        assets.name(rec[0])
        if rec[1] not in ('0','1') or rec[2] not in ('0','1'):raise ValueError('台站坐标标记应为 0 或 1。')
        assets.coord(rec[3:6],[p['nx'],p['ny'],p['nz']],rec[1],'台站 '+rec[0])
        seen.add(rec[0])
    if q.get('in_ddsource_file'):
        from assets import verify_dd
        path=inp(q,'in_ddsource_file','distributed.nc')
        verify_dd(path,q)
    grid=q['grid_generation_method']
    if 'layer_interp' in grid:assets.validate_grid(inp(grid['layer_interp'],'in_grid_layer_file','grid.gdlay'),q)
    for obj,stem in [(grid,'coord'),(q.get('metric_calculation_method',{}),'metric')]:
        if 'import' in obj:inp(obj,'import',stem,True)
    md=q['medium']
    way=md['input_way']
    if way=='import':inp(md,'import','media',True)
    if way in ('infile_layer','infile_grid'):inp(md,way,'medium.'+('md3lay' if way=='infile_layer' else 'md3grd'))
    if way=='binfile':
        binary=md['binfile']
        for key in list(binary):
            if re.fullmatch(r'(Vp|Vs|rho|epsilon|delta|gamma|Qp|Qs|c[1-6][1-6])',key):
                file=inp(binary,key,key+'.bin')
                if file.stat().st_size!=4*math.prod(binary['size']):raise ValueError(key+' 文件字节数与单精度尺寸不符。')
                if key in ('Qp','Qs'):md[key]=binary[key]
    if md['type']=='viscoelastic_iso' and way in ('infile_layer','infile_grid'):
        for key in ('Qp','Qs'):
            if md.get(key):inp(md,key,key+'.dat')
    # Isolate absolute or parent-relative destinations in the new run.
    for key in (*OUT,'tmp_dir'):
        folder='scratch' if key=='tmp_dir' else 'output'
        parts=[x for x in str(q.get(key,'')).replace('\\','/').split('/') if x and x!='.']
        if parts and (parts[0]==folder or len(parts)==1) and all(re.fullmatch(r'[a-zA-Z0-9_.-]+',x) and x!='..' for x in parts):
            if parts[0]!=folder:parts.insert(0,folder)
        else:parts=[folder]
        q[key]='./'+'/'.join(parts)
        if not only_check:(d/q[key]).mkdir(parents=True,exist_ok=True)
    if not only_check:
        for srcfile,to in files:shutil.copyfile(srcfile,d/to)
        model.dump(d/'case.json',q)
    return q,files

def check(d):
    d=Path(d)
    sac=sorted((d/'output').rglob('*.sac'))
    nc=sorted((d/'output').rglob('*.nc'))
    if not (sac or nc):raise ValueError('没有找到 SAC 或 NetCDF 输出。')
    q=parse((d/'case.json').read_text(encoding='utf8'))
    event=next(lines(d/q['in_source_file']))[0]
    st=lines(d/q['in_station_file'])
    n=int(next(st)[0])
    for _ in range(n):
        s=next(st)[0]
        if q['medium']['type']!='acoustic_iso':
            for key in results.COMP:
                if not (d/q['output_dir']/f'{event}.{s}.{key}.sac').is_file():raise ValueError(f'缺少台站 {s} 的 {key} 记录。')
    for line in q.get('receiver_line',[]):
        for j in range(line['grid_index_count']):
            for key in results.COMP:
                filename=f"{event}.{line['name']}.no{j}.{key}.sac"
                if not (d/q['output_dir']/filename).is_file():raise ValueError('缺少测线文件 '+filename)
    for path in sac:results.read_sac(path)
    names=[f.name for f in nc]
    def expect(stem,n):
        if sum(x.startswith(stem+'_px') for x in names)!=n:raise ValueError(stem+' 的分块数量不符。')
    px,py=[q.get('number_of_mpiprocs_'+a,1) for a in 'xy']
    for key,stem in [('grid','coord'),('media','media'),('metric','metric')]:
        if q.get('is_export_'+key,1):expect(stem,px*py)
    if 'free' in q.get('boundary_z_top',{}):expect('PG_V_A_D',px*py)
    for axis,i,num in zip('xyz','ijk',[py,px,px*py]):
        for j in q.get('slice',{}).get(axis+'_index',[]):expect('slice'+axis+'_'+i+str(j),num)
    for snap in q.get('snapshot',[]):
        if not any(x.startswith(snap['name']+'_px') for x in names):raise ValueError('未写出快照 '+snap['name'])
    if q.get('output_all') and not any(x.startswith('w3d_') for x in names):raise ValueError('未写出完整波场。')
    for path in nc:
        with results.LOCK,Dataset(path) as f:
            if not f.variables:raise ValueError('NetCDF 文件为空 '+path.name)
            if 'time' in f.variables:
                t=f['time'][:]
                if not len(t) or not np.isfinite(t).all() or np.ma.is_masked(t):raise ValueError('时间轴缺损 '+path.name)
    return dict(sac=len(sac),netcdf=len(nc),checks='SAC sample validity and NetCDF headers/time axes')
