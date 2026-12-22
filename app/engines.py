"""Isolated workspaces. Use the selected upstream program, never edit its source."""
import re,json,sys,os,shutil,math,datetime,hashlib
from pathlib import Path
from fields import *
def locate():
    for base in [Path(sys.executable).absolute(),ROOT]:
        for p in base.parents:
            for b in [p/'work/rupture',p]:
                if (b/'raw/dyncfs-main').is_dir():return b
    return Path.home()/'RuptureStudio'
HOME=locate()
def discover():
    mat=sorted(Path(os.environ.get('ProgramFiles','C:/Program Files')).glob('MATLAB/R*/bin/matlab.exe') if os.name=='nt' else Path('/Applications').glob('MATLAB_R*.app/bin/matlab'))
    p=HOME/'dynvenv/bin/python'
    settings={'matlab':str(mat[-1]) if mat else shutil.which('matlab') or '',
        'python':str(p) if p.exists() else shutil.which('python') or '',
        'cg':'','dest':str(Path.home()/'RuptureStudio'/'任务')}
    if sys.platform=='darwin':settings['boxed']=str(HOME/'gf/win') if (HOME/'gf/win/app/Boxedwine.app').is_dir() else ''
    for k,x in enumerate(MODULES):
        root=HOME/'raw'/x
        if k==0:root=root/'JointInversion'
        if k==3:root=next(root.rglob('main_autoinv.m'),root/'Inversion Codes/main_autoinv.m').parent
        settings[str(k)]=str(root) if root.is_dir() else ''
    desk=HOME.parent.parent/'outputs/CGFD3D Desk 2.app'
    if desk.is_dir():settings['cg']=str(desk)
    return settings
def resolve(base,x):
    if not x:return None
    return (Path(base)/Path(x).expanduser()).resolve()
def quote(x):return "'"+str(x).replace("'","''")+"'"
def literal(x):
    if isinstance(x,str):return quote(x)
    if isinstance(x,list):return '['+' '.join(literal(n) for n in x)+']'
    if not isinstance(x,(float,int)) or not math.isfinite(x):raise ValueError('请使用有限数值')
    return str(x)
def validate(i,p,b):
    b=Path(b)
    if not (i==3 and p.get('_build')) and not (b/ENTRY[i]).is_file():raise ValueError('请在「计算环境」指定包含 '+ENTRY[i]+' 的原程序目录')
    for k,(title,val,kind) in flat(i).items():
        v=p[k]
        if isinstance(val,str):
            if not isinstance(v,str) or re.search(r'[\n\r\x00]',v):raise ValueError(title+' 含有非法字符')
        else:
            if isinstance(val,list) and (not isinstance(v,list) or len(v)!=len(val)):raise ValueError(title+' 数量错误')
            if any(type(n) not in (int,float) or not math.isfinite(n) for n in (v if isinstance(val,list) else [v])):raise ValueError(title+' 需要有限数值')
            if type(kind)==list and (type(v)!=int or v not in range(len(kind))):raise ValueError(title+' 选项错误')
    def need(key,isdir=False):
        f=resolve(b,p[key])
        if not f or not (f.is_dir() if isdir else f.is_file()):raise ValueError('找不到'+flat(i)[key][0]+' · '+(str(f) if f else '未选择路径'))
    if i==4:
        need('path_input',True)
        if p['_library']:need('_library',True)
        return
    if i==3:
        if p['_build']:
            need('_inp')
            import spgrn
            spgrn.Input(resolve(b,p['_inp'])).check()
            if p['_build']==2:spgrn.original(b)
            else:spgrn.engine(b)
            return
        need('folder',True);need('pathg',True)
        if not (resolve(b,p['pathg'])/'GreenInfo.dat').is_file():raise ValueError('IDS 需要已建成的格林函数库，目录内缺少 GreenInfo.dat。')
        from green import Library
        lib=Library(resolve(b,p['pathg']))
        if len(list(resolve(b,p['folder']).glob('*.txt')))!=1:raise ValueError('事件目录应含一个事件清单 TXT 文件')
        for k in ['inMt','inEa','rate0','_iter1','_iter2']:
            if int(p[k])!=p[k] or p[k]<1:raise ValueError('事件编号、采样率和迭代次数需为正整数')
        if p['inMt'] not in (1,2) or p['inEa']<1 or p['rate0']<=0:raise ValueError('节面为 1 或 2，事件号和采样率必须为正')
        return lib.warning
    std=defaults(i)
    w=[p[k] for k in std if k.startswith('weight_')]
    if min(w)<0 or not max(w):raise ValueError('权重不能为负，至少启用一类数据')
    if abs(p['epi'][0])>90 or abs(p['epi'][1])>180:raise ValueError('震中纬度或经度越界')
    if min(*p['gridsize'],p['vrup'],p['lensub'],p['lenrup'],p.get('srate',1))<=0 or p['lenrup']>p['lensub']:raise ValueError('检查网格尺寸、速度、采样率和破裂时长')
    if any(abs(n*p.get('srate',1)-round(n*p.get('srate',1)))>1e-7 for n in [p['lensub'],p['lenrup']]):raise ValueError('时间窗乘采样率必须为整数')
    need('_earth')
    if i==2:
        need('_geom')
        if p['ifastf']:raise ValueError('多断层版的主入口标明 ASTF 分支不可用')
    if i==1 and (min(*p['grid'],*p['source'])<1 or any(s>g or int(g)!=g or int(s)!=s for s,g in zip(p['source'],p['grid']))):raise ValueError('检查单断层网格与起破点行、列')
    if i in (1,2) and not any(p.get('weight_'+k) for k in ('tele','sm','wphase')):raise ValueError('旧版需要至少一种波形约束')
    if i==0 and p['weight_gps'] and not any(p['weight_'+k] for k in ['tele','sm','wphase']):raise ValueError('原程序 GPS 权重归一化需要 P 波、强震动或 W 相。')
    if i==0:
        if p['ifastf'] and (not p['_planes'] or p['rakevar'] or not p['weight_tele'] or not p['ifcalg_tele']):
            raise ValueError('ASTF 依赖单断层网格和到时矩阵。请选择单断层、固定滑动角、启用远震 P 并重算格林函数。')
        if p['weight_wphase']:
            if not p['wphasetp']:raise ValueError('发布包缺少 getobg_wphase0d.m')
            need('_obc')
        if p['weight_gps'] and not any(p['weight_'+k] for k in ['tele','tele_SH','sm','wphase']):raise ValueError('GPS 分支依赖波形归一化。静态观测请使用静态 GNSS。')
        if p['dep']<p['topDepth'] or p['topDepth']<0:raise ValueError('请核对震源深度和断层顶深')
        for n in ('1' if p['_planes'] else '12'):
            if not p['_planes'] and p['_use'+n]:need('_anchor'+n)
            st,dp=p['_sd'+n]
            if not (0<dp<=90 and 0<=st<=360):raise ValueError('倾角应在 0 至 90 度之间，走向应在 0 至 360 度之间')
            for j,(a,h) in enumerate(zip(p['_size'+n],p['gridsize'][::-1])):
                if a<=0 or abs(a/h-round(a/h))>1e-7:raise ValueError('断层宽度和长度必须分别为倾向和走向网格间距的整数倍')
                q=p['joinpoint'][j]
                if n=='1' and (q<1 or int(q)!=q or q>a/h):raise ValueError('起破行列从 1 开始且必须位于第一段断层内')
    for k in ('gps','static_gnss','insar'):
        if p.get('weight_'+k):need('file_'+k)
    for k in ('tele','tele_SH','sm','wphase'):
        if not p.get('weight_'+k):continue
        if p['ifcalg_'+k]:
            need('file_'+k);need('gpath_'+('tele' if k=='tele_SH' else k),True)
        else:
            c='_cache_'+k
            need(c)
            if i!=1 and resolve(b,p[c])==resolve(b,std[c]) and any(p[key]!=std[key] for key in [x[0] for x in fields(i)['断层几何']]+['file_'+k]):
                raise ValueError(k+' 的断层或观测已更改。请选取匹配的新缓存，或启用重新计算。')
    for k,v in p.items():
        if k.startswith('band_') or k in ('_tra','_rot'):
            if not (0<v[0]<v[1]):raise ValueError('频带下限应为正数且小于上限')
def create_job(dest,i):
    d=Path(dest).expanduser().absolute()/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'_'+MODULES[i].split('-')[0])
    d.mkdir(parents=True,exist_ok=False)
    return d
def replace(s,k,value):
    pat=r'(?m)^'+re.escape(k)+r'[ \t]*=[ \t]*(?:\[[^\]]*\]|[^;\n]*);'
    s,n=re.subn(pat,lambda m:k+' = '+value+';',s,count=1)
    if not n:raise ValueError('原程序版本不匹配，找不到参数 '+k)
    return s
def prepare(i,p,settings,d):
    b=Path(settings[str(i)]).expanduser().absolute()
    if i==3 and p.get('_hn_case'):
        from hncase import stage
        return stage(p,settings,Path(d).absolute())
    validate(i,p,b)
    main=b/ENTRY[i]
    if i==3 and p['_build']:
        import spgrn
        main=spgrn.original(b) if p['_build']==2 else spgrn.engine(b)
    d=Path(d).absolute()
    data={'module':i,'params':p,'engine':str(b),'sha256':hashlib.sha256(main.read_bytes()).hexdigest()}
    (d/'project.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf8')
    if i==3 and p['_build']:
        import_ids_template(resolve(b,p['_inp']),d)
        if p['_build']==2:(d/'offshore.inp').write_bytes(spgrn.Input(d/'offshore.inp').data(True))
        data.update(executable=main.name,template_sha256=hashlib.sha256((d/'offshore.inp').read_bytes()).hexdigest())
        (d/'project.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf8')
        return [str(main)],{'GFORTRAN_UNBUFFERED_ALL':'1'}
    if i==4:
        cfg=ini()
        for sec in cfg.sections():
            for k in cfg[sec]:
                if k=='path_output':
                    dest=d/'out'
                    dest.mkdir(exist_ok=True)
                    if os.name!='nt' and (len(str(dest))>30 or not str(dest).isascii() or ' ' in str(dest)):
                        import tempfile
                        link=Path(tempfile.mkdtemp(prefix='rs',dir='/tmp'))/'o'
                        link.symlink_to(dest,target_is_directory=True)
                        v=str(link)
                    elif os.name=='nt':
                        import tempfile
                        v=tempfile.mkdtemp(prefix='rs_',dir=Path.home())
                    else:v=str(dest)
                elif k=='path_input':v=str(resolve(b,p[k]))
                else:v=str(bool(p[k])) if isinstance(p[k],int) else p[k]
                cfg[sec][k]=v
        if p['_library']:
            for name in ['grn_s','grn_d']:
                src=resolve(b,p['_library'])/name
                if src.is_dir():shutil.copytree(src,d/'out'/name)
        with (d/'case.ini').open('w',encoding='utf8') as f:cfg.write(f)
        env={'PYTHONPATH':os.pathsep.join([str(b),str(HOME/'python-lib')]),'PYTHONUTF8':'1'}
        actions=['--create-static-lib','--compute-static-cfs-fix-depth'] if DYN[p['_action']]=='static-grid' else ['--'+DYN[p['_action']]]
        return [settings['python'],'-u','-m','dyncfs.main','--config',str(d/'case.ini')]+actions,env
    try:s=main.read_text(encoding='utf-8-sig')
    except UnicodeError:s=main.read_text(encoding='gb18030',errors='replace')
    for k,(_,_,kind) in flat(i).items():
        if k.startswith('_'):continue
        val=p[k]
        if kind in ('file','dir') and val:val=str(resolve(b,val))+(os.sep if kind=='dir' else '')
        s=replace(s,k,literal(val))
    indexed=False
    if i==3:
        from green import Library
        indexed=Library(resolve(b,p['pathg'])).indexed
    if os.name!='nt' or indexed:
        source=b/('seekg_wang.m' if i==3 else 'code/seekg_wang.m')
        if not source.is_file() and indexed:raise ValueError('按层编号的库需要原包中的 seekg_wang.m。')
        if source.is_file():
            text=source.read_bytes().decode('utf8',errors='replace')
            if os.name!='nt':
                text=text.replace(r"'\GreenInfo","'/GreenInfo").replace(r"'\grn_d","'/grn_d")
            if indexed:
                old='num2str(round(depg(ndep)))'
                if old not in text or 'distdeg=dist/km2deg;' not in text:raise ValueError('请核对 IDS 格林函数读取程序版本。')
                text=text.replace(old,'num2str(ndep)').replace('distdeg=dist/km2deg;', '''assert(min(dep)>=min(depg)-0.051 && max(dep)<=max(depg)+0.051 && min(dist)>=min(dist0) && max(dist)<=max(dist0),'Source outside Green library coverage');
distdeg=dist/km2deg;''')
            (d/source.name).write_text(text,encoding='utf8')
    if i<3:
        shutil.copyfile(resolve(b,p['_earth']),d/'earth.mat')
        for k in ('tele','tele_SH','sm','wphase'):
            if p.get('weight_'+k) and not p['ifcalg_'+k]:
                shutil.copyfile(resolve(b,p['_cache_'+k]),d/('obg_'+k+'.mat'))
    if i==0:
        s=s[:s.index('% ---------------- Unpack')]
        for key,prefix in [('dipstrike_multifault','_sd'),('sizeFault','_size')]:
            if not p['_planes']:s=replace(s,key,'['+literal(p[prefix+'1'])+';'+literal(p[prefix+'2'])+']')
        if p['_planes']:
            s=replace(s,'sizeFault',literal(p['_size1']))
            s=replace(s,'dipstrike_multifault',literal(p['_sd1']))
            left=s.index('[faultIndex, faultCenter, faultEdge, grid_RowCol, gridsize, joinpoint] =')
            right=s.index('faultEdge = changefaultbian',left)
            s=s[:left]+("[faultIndex, faultCenter, faultEdge, grid_RowCol] = fault_constructing(epi, fault, gridsize, sizeFault, joinpoint, dep_multifault(1));\ngrid=grid_RowCol;\n")+s[right:]
        s=replace(s,'fault',literal(p['_sd1']+[p['_rake']]))
        s=replace(s,'useSavedBasePoint',literal([p['_use1'],p['_use2']]))
        s=replace(s,'bandsm',"struct('tra_base',"+literal(p['_tra'])+",'rot_base',"+literal(p['_rot'])+")")
        s=replace(s,'isplot','0')
        s=re.sub(r"(?ms)^plotFaultModelDesign\(.*?\);","save('Sall.mat','Sall');disp('Geometry ready');",s,count=1)
        s=s.replace('if ifastf == 1','if ~isStatic\nif ifastf == 1',1).replace('coreInput = struct();',"end\ndisp('Data ready');\ncoreInput = struct();",1)
        if p['weight_wphase']:
            s=s.replace("if ~exist('obc'", "load("+quote(resolve(b,p['_obc']))+",'obc','G2');\n        if ~exist('obc'",1)
        f=b/'code/fault_constructing2fault.m'
        (d/f.name).write_text(re.sub(r"anchorDir = '[^']+';","anchorDir = pwd;",f.read_text(encoding='utf8')),encoding='utf8')
        for n in '12':
            if not p['_planes'] and p['_use'+n]:shutil.copyfile(resolve(b,p['_anchor'+n]),d/('fault'+n+'_surface_anchor_point.mat'))
        s+="\ndisp(invResult);save('answer.mat','invResult','faultCenter','grid_RowCol','faultIndex','gridsize','Sall','miun','faultEdge','fault','epi','srate','varAngle','joinpoint','isStatic','dep','topDepth','source','-v7');\n"
        s+="if ~isStatic,save('answer.mat','locat','locat_sh','locasm','locaw','mm','difsrate','Lenori','-append');end\n"
    elif i in (1,2):
        if i==2:shutil.copyfile(resolve(b,p['_geom']),d/'faultwenchuannew2.mat')
        s=s[:s.index('save(savefile)')]+"\nsave('answer.mat','-v7');\n"
    else:
        s=s[:s.index('% ==============Part 3')]
        s=s.replace('iter=5;',f"iter={p['_iter1']};").replace('iter=30;',f"iter={p['_iter2']};")
        if os.name!='nt':s=s.replace("'\\'","'/'")
        s+=""" 
clear g substfa
stf=sum(substf,2);
Moment=sum(slip(:).*miu(:)*prod(gridsize)*1e6);
mw=m2m(Moment);
[~,durtime]=min(abs(cumsum(stf)/sum(stf)-0.99));
slip_model=Slip_Info(epi,depth,grid,gridsize,source,locasub,locadep,fault,slip,substf(1:durtime,:),Moment,mw,Dname,earth,Event,[pwd filesep]);
save('answer.mat','-v7');
"""
    s="addpath(genpath("+quote(b)+"));set(groot,'defaultFigureVisible','off');disp('Rupture Studio');\n"+s+"\ndisp('Calculation complete');\n"
    (d/'calc.m').write_text(s,encoding='utf8')
    return [settings['matlab']]+(['-wait'] if os.name=='nt' else [])+['-batch','calc'],{}
def import_ids_template(src,d):
    from spgrn import stage
    return stage(src,d)
