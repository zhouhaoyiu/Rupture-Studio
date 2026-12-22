"""Bidirectional form projection for forward/par_t.c, pinned to 24504298."""
from pathlib import Path
from copy import deepcopy
import json,math,re
import native
from assets import (check,number,vec,text,name,source,stations,layers,fault,CIJ)
FACES='x_left x_right y_front y_back z_bottom z_top'.split()
FACE_NAMES=['左侧 X−','右侧 X+','前侧 Y−','后侧 Y+','底面 Z−','顶面 Z+']
BIN=['rho','Vp','Vs','Qp','Qs','epsilon','delta','gamma']+CIJ
FLAGS=dict(is_export_grid=1,is_export_metric=1,is_export_media=1,is_export_source=0,output_all=0,source_surface_force_is_strict=1,check_stability=1)
GRID='grid_generation_method'
METRIC='metric_calculation_method'
NX='number_of_total_grid_points_'
PX='number_of_mpiprocs_'
QC='check_nan_every_nummber_of_steps'
FILES=['output_dir','grid_export_dir','media_export_dir','source_export_dir','tmp_dir']
def original(q):
    d={k:str(int(q.get(k,v))) for k,v in FLAGS.items()}
    for a in 'xyz':d['n'+a]=q[NX+a]
    for a in 'xy':d['p'+a]=q.get(PX+a,1)
    for key in FILES:d[key]=q.get(key,'./scratch' if key=='tmp_dir' else './output')
    d.update(clock='auto' if q.get('size_of_time_step',-1)<0 else 'steps' if q.get('number_of_time_steps',-1)>0 else 'length',
        t0=q.get('time_start',0),qc=q.get(QC,0),srcmode='file',srcpath=q.get('in_source_file',''),stmode='file',stationpath=q.get('in_station_file',''),
        dd='file' if q.get('in_ddsource_file') else 'off',ddpath=q.get('in_ddsource_file',''),batch=q.get('ddsource_nt_per_read',100),
        point=str(q.get('ddsource_add_at_point',1)),spatial=q.get('source_spatial_distribution_type','gauss'))
    for key,k in [('size_of_time_step','dt'),('number_of_time_steps','steps'),('time_window_length','length')]:
        if q.get(key,-1)>0:d[k]=q[key]
    for k in ('dis_grid_at_zindx','dis_grid_factor'):d[k]=text(q.get(k,[]))
    g=q[GRID]; d['grid']=next(a for a in ['layer_interp','cartesian','import'] if a in g)
    if 'cartesian' in g:d.update(origin=text(g['cartesian']['origin']),stepsize=text(g['cartesian']['inteval']))
    if 'import' in g:d['coordpath']=g['import']
    if 'layer_interp' in g:
        r=g['layer_interp']
        d.update(gdpath=r['in_grid_layer_file'],refine=text(r.get('refine_factor',[1]*3)),start=text(r.get('horizontal_start_index',[3]*2)),vertical=r.get('vertical_last_to_top',0))
    metric=q.get(METRIC,{})
    d.update(metric='import' if 'import' in metric and 'calculate' not in metric else 'calculate',metricpath=metric.get('import',''))
    for a in FACES:
        b=q.get('boundary_'+a,{})
        k=next((x for x in ('free','cfspml','ablexp') if x in b),'off')
        d[a]=k
        if k in ('cfspml','ablexp'):
            for f,v in b[k].items():d[a+f]=v
    m=q['medium']
    d.update(typ=m['type'],way=m['input_way'],eq=m.get('equivalent_medium_method','loc'),code=m.get('code',''),mdimport=m.get('import',''))
    for a in ('infile_layer','infile_grid','Qp','Qs'):d[a]=m.get(a,'')
    for k,v in m.get('binfile',{}).items():d['bin'+k]=text(v) if isinstance(v,list) else v
    for a in ('Qp','Qs'):
        if m['input_way']=='binfile' and m.get(a):d['bin'+a]=m[a]
    v=q.get('visco_config',{})
    d['visco']=v.get('type','off')
    for key in ('Qs_freq','number_of_maxwell','min_freq','max_freq','refer_freq'):
        if key in v:d[key]=v[key]
    d['lines']=[[s['name'],text(s['grid_index_start']),text(s['grid_index_incre']),s['grid_index_count']] for s in q.get('receiver_line',[])]
    d['snaps']=[[s['name'],text(s['grid_index_start']),text(s['grid_index_count']),text(s['grid_index_incre']),s.get('time_index_start',0),s['time_index_incre'],*[str(int(s.get('save_'+k,0))) for k in ('velocity','stress','strain')]] for s in q.get('snapshot',[])]
    for axis in 'xyz':d['slice'+axis]=text(q.get('slice',{}).get(axis+'_index',[]))
    return d

def compile_form(d,base,orig=None,embedded=None):
    q=deepcopy(orig or {})
    made={}
    def attach(key,value):
        path='@desk/'+key
        made[path]=value
        return path
    def i(key):return number(d[key],key,int)
    def f(key):return number(d[key],key)
    def v(key,n=3,kind=int):return vec(d[key],n,key,kind)
    dims=[i('n'+a) for a in 'xyz']
    for a,n in zip('xyz',dims):q[NX+a]=n
    for a in 'xy':q[PX+a]=i('p'+a)
    for k in FLAGS:q[k]=i(k)
    q[QC]=i('qc')
    check(i('qc')>=0,'NaN 日志步距不能为负数。')
    q['time_start']=f('t0')
    for k in ('size_of_time_step','time_window_length','number_of_time_steps'):q.pop(k,None)
    auto=d['clock']=='auto'
    if not auto:
        q['size_of_time_step']=f('dt')
        check(f('dt')>0,'时间步长必须为正。')
    else:check(q['check_stability'] and d['typ']!='elastic_aniso','自动步长需开启稳定性检查。一般各向异性须手动给定步长。')
    if d['clock']=='steps':q['number_of_time_steps']=i('steps')
    else:q['time_window_length']=f('length')
    check(len(v('dis_grid_factor',None))==len(v('dis_grid_at_zindx',None)),'间断网格索引和倍率数量不一致。')
    for k in ('dis_grid_factor','dis_grid_at_zindx'):
        q.pop(k,None)
        if d[k]:q[k]=v(k,None)
    if d['grid']=='cartesian':grid=dict(cartesian=dict(origin=v('origin',3,float),inteval=v('stepsize',3,float)))
    elif d['grid']=='import':grid={'import':d['coordpath']}
    else:
        check(0 not in v('refine'),'网格细化系数不能为零。')
        grid=dict(layer_interp=dict(in_grid_layer_file=d['gdpath'],refine_factor=v('refine'),horizontal_start_index=v('start',2),vertical_last_to_top=i('vertical')))
    q[GRID]=grid
    q[METRIC]={'calculate':1} if d['metric']=='calculate' else {'import':d['metricpath']}
    room=dims.copy()
    for j,a in enumerate(FACES):
        key='boundary_'+a
        q.pop(key,None)
        kind=d[a]
        if kind=='off':continue
        if kind=='free':
            check(j==5,'自由表面只能放在顶面。')
            q[key]={'free':'timg'}
        else:
            n=i(a+'number_of_layers')
            vel=f(a+'ref_vel')
            check(n>0 and vel>0,FACE_NAMES[j]+'的层数、参考速度须为正。')
            room[j//2]-=n
            b=dict(number_of_layers=n,ref_vel=vel)
            if kind=='cfspml':
                b.update(alpha_max=f(a+'alpha_max'),beta_max=f(a+'beta_max'))
                check(b['alpha_max']>=0 and b['beta_max']>=1,'请检查 CFS-PML 的 α、β 上限。')
            q[key]={kind:b}
    check(min(room)>0 and all(n>=6*r for n,r in zip(room,(i('px'),i('py'),1))),'吸收层与并行划分占用过多网格，请扩大内部区域。')
    typ=d['typ'];way=d['way'];vis=d['visco']
    aniso=typ in ('elastic_vti','elastic_aniso')
    check(typ!='acoustic_iso','当前主程序没有声学时间推进，不能将其作为已实现的计算。')
    check(not (way=='binfile' and aniso),'上游未实现各向异性二进制读入，请使用层模型、三维格点或分块。')
    check((typ=='viscoelastic_iso')==(vis=='gmb'),'黏弹性各向同性与广义 Maxwell 需要配套选择。')
    check(vis!='graves_Qs' or way in ('code','import'),'Graves 的 Qs 需使用内置模型或带 Qs 的分块，普通层文件分支不读取它。')
    m=dict(type=typ,input_way=way,equivalent_medium_method=d['eq'])
    if way in ('table','infile_layer','infile_grid'):
        check(d['eq']!='tti' or typ=='elastic_aniso','TTI 等效方法需要一般各向异性介质。')
    if way=='table':
        md=layers(d,typ)
        m.update(input_way='infile_layer',infile_layer=attach('medium.md3lay',md.pop('layer')))
        for k,a in md.items():m[k]=attach(k+'.md3lay',a)
    if way=='code':m['code']=d['code']
    if way in ('infile_layer','infile_grid'):
        m[way]=d[way]
        if typ=='viscoelastic_iso':m.update(Qp=d['Qp'],Qs=d['Qs'])
    if way=='import':m['import']=d['mdimport']
    if way=='binfile':
        order=[d['bindim'+str(j)] for j in (1,2,3)]
        check(sorted(order)==list('xyz'),'三个文件维度必须各出现一次。')
        b={f'dim{j+1}':a for j,a in enumerate(order)}
        b.update(size=v('binsize'),origin=v('binorigin',3,float),spacing=v('binspacing',3,float))
        check(min(b['size'])>=2 and all(h>0 or (h<0 and a=='z') for h,a in zip(b['spacing'],order)),'二进制维度至少为 2，X、Y 间距为正，Z 非零。')
        for k in BIN:
            if d.get('bin'+k) and (k in ('rho','Vp','Vs') or (k in ('Qp','Qs') and typ=='viscoelastic_iso')):b[k]=d['bin'+k]
        check(all(b.get(k) for k in BIN[:3]),'需要密度、Vp、Vs 三个二进制文件。')
        if typ=='viscoelastic_iso':
            for k in ('Qp','Qs'):
                check(b.get(k),'还需要二进制 '+k)
                m[k]=b[k]
        m['binfile']=b
    q['medium']=m
    if not auto and d['clock']=='length':check(f('length')>=f('dt'),'时长不应小于单步时间。')
    q.pop('visco_config',None)
    if vis=='graves_Qs':
        q['visco_config']=dict(type=vis,Qs_freq=f('Qs_freq'))
        check(f('Qs_freq')>0,'参考频率应为正。')
    if vis=='gmb':
        q['visco_config']=dict(type=vis,number_of_maxwell=i('number_of_maxwell'),max_freq=f('max_freq'),min_freq=f('min_freq'),refer_freq=f('refer_freq'))
        check(i('number_of_maxwell')>=2 and 0<f('min_freq')<f('max_freq') and f('refer_freq')>0,'请检查 Maxwell 数量（至少 2）、频率范围和参考频率。')
    if d['srcmode']=='zero':check(d['dd']!='off','已选择仅有限断层，请在有限断层页启用分布式源。')
    q['in_source_file']=d['srcpath'] if d['srcmode']=='file' else attach('event.src',source(d,dims))
    q['source_spatial_distribution_type']=d['spatial']
    q['in_station_file']=d['stationpath'] if d['stmode']=='file' else attach('stations.txt',stations(d['stations'],dims))
    for k in ('in_ddsource_file','ddsource_add_at_point','ddsource_nt_per_read'):q.pop(k,None)
    if d['dd']!='off':
        check(i('point')==1,'上游分布式震源只实现了点注入。')
        check(not aniso,'上游 VTI 与一般各向异性推进未接入分布式源，请使用多点常规震源。')
        check(i('batch')>0,'每次读取的时间步数必须为正。')
        q.update(ddsource_add_at_point=1,ddsource_nt_per_read=i('batch'),in_ddsource_file=d['ddpath'] if d['dd']=='file' else attach('fault.nc',fault(d,q,dims)))
    q['slice']={}
    for a,n in zip('xyz',dims):
        arr=v('slice'+a,None)
        check(len(set(arr))==len(arr) and all(0<=j<n for j in arr),a.upper()+' 切片索引重复或越界。')
        if arr:q['slice'][a+'_index']=arr
    q['snapshot']=[]
    q['receiver_line']=[]
    for key in ('lines','snaps'):
        snap=key=='snaps'
        for j,r in enumerate(d[key]):
            label=('快照' if snap else '测线')+f'第 {j+1} 行'
            start=vec(r[1],3,label+'起点',int)
            inc=vec(r[3 if snap else 2],3,label+'间隔',int)
            b=dict(name=name(r[0]),grid_index_start=start,grid_index_incre=inc)
            if snap:
                check(r[0] not in ('PG_V_A_D','coord','media','metric') and not r[0].startswith(('slice','w3d')),label+'名称与输出文件冲突。')
                count=vec(r[2],3,label+'点数',int)
                check(min(inc)>0,label+'采样间隔必须为正数。')
                count=[(n-s-1)//h+1 if c==-1 else c for n,s,h,c in zip(dims,start,inc,count)]
                t,di,vel,stress,strain=vec(r[4:],5,label,int)
                check(di>0 and t>=0 and vel+stress+strain>0 and all(x in (0,1) for x in (vel,stress,strain)),label+'时间或分量不正确。')
                check(not (aniso and strain),'各向异性快照无法使用上游的各向同性应变换算。')
                b.update(grid_index_count=count,time_index_start=t,time_index_incre=di,save_velocity=vel,save_stress=stress,save_strain=strain)
            else:
                c=number(r[3],label+'点数',int)
                count=[c]*3
                b.update(grid_index_count=c)
            check(all(0<=s<n and c>0 and 0<=s+h*(c-1)<n for s,n,h,c in zip(start,dims,inc,count)),label+'端点越界，点数指采样后的数量。')
            q['snapshot' if snap else 'receiver_line'].append(b)
    for k in ('snapshot','receiver_line','slice'):
        if not q[k]:del q[k]
    for k in FILES:q[k]=d[k]
    obj=native.native_project(json.dumps(q,ensure_ascii=False,indent=2,allow_nan=False),base)
    obj.update(made={**(embedded or {}),**made},name=d.get('title') or '高级算例')
    return obj
