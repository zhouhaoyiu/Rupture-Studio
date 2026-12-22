"""Graphical forms. Scalars, fixed-size vectors, file and directory selectors."""
from pathlib import Path
import configparser,sys
ROOT=Path(__file__).resolve().parent
NAMES=['联合反演 2026','单断层 2024','多断层 2024','IDS 自动反演','DynCFS 应力变化']
ENTRY=['mainInversion.m','joint_invt.m','joint_invt_pro.m','main_autoinv.m','dyncfs/main.py']
PACK=['JointInversion2026.zip','jointinv_2024.06.zip','jointinv_2024.06-pro.zip','Automatic Inversion Codes.rar','dyncfs.zip']
MODULES=['j26-unpacked','single-unpacked','multi-unpacked','Automatic Inversion Codes','dyncfs-main']
DYN=['compute-static-cfs-fix-depth','compute-static-cfs','create-static-lib','run-static','compute-dynamic-cfs-fix-depth','compute-dynamic-cfs','create-dynamic-lib','run-dynamic','run-all','static-grid']
DYNTEXT=['静态 · 定深平面','静态 · 接收断层','静态 · 构建应力库','静态 · 全流程','动态 · 定深平面','动态 · 接收断层','动态 · 构建应力库','动态 · 全流程','静态和动态全流程','静态建库与定深计算']
DYNSEC=['数据与任务','断层与应力','定深平面','格林函数范围','时间窗','并行计算','默认配置','静态计算','动态计算']
DYNLABELS="""数据目录 结果目录 最优取向类型 构造应力类型 构造主应力 有效摩擦系数 孔隙压力系数 源断层编号 源断层网格 源断层参考纬经度 接收断层编号 接收断层网格 接收断层参考纬经度 地球模型层数 球形地球 滑移阈值 截取时间函数 观测深度/km 纬度范围 经度范围 纬度步长 经度步长 震源深度范围 震源深度步长 观测深度范围 观测深度步长 距离单位 距离范围 距离步长 震源采样间隔/s 应力采样间隔/s 采样点数 最大频率/Hz 进程数 检查已完成项 使用默认配置 波数采样率 分层介质 拉梅常数λ/Pa 剪切模量μ/Pa 最大慢度 抗混叠系数 自由表面 子波时长/s 输出物理量 慢度积分算法 波数估计误差 震源半径比 慢度窗 折合速度 子波类型 扁平地球变换 折合时间 震源半径 转向点滤波 转向参数1 转向参数2 重力截止频率 重力谐波 球型分量 环型分量 最小谐波阶 最大谐波阶 物理频散""".split()
def ini(path=None):
    cp=configparser.ConfigParser(interpolation=None,inline_comment_prefixes=('#',';'))
    cp.optionxform=str
    with open(path or ROOT/'ludian.ini',encoding='utf8') as f:cp.read_file(f)
    return cp
def fields(i):
    out={}
    def group(name):
        nonlocal page
        page=out.setdefault(name,[])
    page=None
    def a(key,title,val,kind=None):page.append((key,title,val,kind))
    def switch(key,title,val=1):a(key,title,val,['关闭','启用'])
    def file(key,title,val=''):a(key,title,val,'file')
    if i==4:
        labels=iter(DYNLABELS)
        cfg=ini()
        for n,sec in enumerate(cfg.sections()):
            group(DYNSEC[n])
            if not n:
                a('_action','计算内容',0,DYNTEXT)
                a('_library','已有计算目录（可选）','','dir')
            for k,v in cfg[sec].items():
                title=next(labels)
                if k=='path_output':continue
                if k=='path_input':a(k,title,'examples/ludian/input','dir')
                elif v in ['True','False']:switch(k,title,int(v=='True'))
                else:a(k,title,v,'text')
        return out
    if i==3:
        group('强震动与格林函数')
        a('_build','工作方式',0,['IDS 自动反演','Windows · 原版 EXE 建库'] if sys.platform=='win32' else ['IDS 自动反演','Mac 原生建库 · SPGRN2012','原版 EXE 对照 · Boxedwine'])
        file('_inp','建库参数模板',str(ROOT/'samples/offshore.inp'))
        a('folder','事件目录（含清单）','../strong_motion','dir')
        from green import bundled
        a('pathg','格林函数库',bundled(),'dir')
        a('inMt','节面编号',1)
        a('inEa','事件行号',1)
        a('rate0','输入采样率 / Hz',4)
        a('dtime','截去起始时长 / s',0)
        a('_iter1','初筛迭代次数',5)
        a('_iter2','反演迭代上限',30)
        return out
    new=i==0
    single=i==1
    group('断层几何')
    a('epi','震中 · 纬度、经度',[[10.436,-68.528],[-42.725,173.065],[31.0636,103.3718]][i])
    if new:
        a('_planes','断层模型',0,['双断层','单断层'])
        a('dep','震源深度 / km',20.3)
        a('topDepth','断层顶深 / km',0)
        for t in '12':
            a('_sd'+t,'断层 '+t+' · 走向、倾角 / °',[80,82] if t=='1' else [86,79])
            a('_size'+t,'断层 '+t+' · 宽、长 / km',[45,60] if t=='1' else [45,200])
        a('_rake','参考滑动角 / °',180)
        a('joinpoint','起破行、列、时间 / s',[5,5,0])
        a('shift2_km','平移 · 沿走向、法向 / km',[0,0])
        for t in '12':
            switch('_use'+t,'断层 '+t+' · 复用地表锚点')
            file('_anchor'+t,'地表锚点 '+t,'complex fault/fault'+t+'_surface_anchor_point.mat')
    else:
        a('fault','走向、倾角、滑动角 / °',[219,38,128] if single else [231,35,135])
        if single:
            a('depth','震源深度 / km',21.55)
            a('grid','网格 · 行、列',[8,25])
            a('source','起破点 · 行、列',[4,21])
        else:file('_geom','多断层模型','faultwenchuannew2.mat')
    a('gridsize','网格 · 走向、倾向 / km',[5,5] if new else [10,10])
    file('_earth','地球模型','code/earth.mat' if new else 'earth.mat')
    group('时间与约束')
    if not single:a('srate','反演采样率 / Hz',1)
    a('lensub','子断层时间窗 / s',[100,110,120][i])
    a('lenrup','局部破裂时长 / s',30)
    a('vrup','破裂速度 / (km/s)',[4,3,4][i])
    a('lambda1','空间平滑系数 λ1',[0.6,120,60][i])
    a('lambda2','时间平滑系数 λ2',[0.6,240,120][i])
    if new:a('lambdaStatic','静态平滑系数',1)
    else:a('lambda3','约束系数 λ3',0.01)
    switch('rakevar','允许滑动角变化')
    if new:a('varAngle','滑动角偏移 / °',[-45,45])
    a('set_edge0','边缘滑移置零',1,['无约束','上边缘以外','全部边缘']+(['仅上边缘'] if new else []))
    if not new:switch('isdis','位移记录')
    group('观测与权重')
    channels={'tele':('远震 P',[1,1,0.5]),'tele_SH':('远震 SH',[1,0,0]),'sm':('强震动',[0,1,1]),'wphase':('W 相',[0,0,1]),'gps':('GPS',[0,1,1]),'static_gnss':('静态 GNSS',[1,0,0]),'insar':('InSAR',[1,1,0])}
    for k,(t,w) in channels.items():
        if not new and k in ('tele_SH','static_gnss') or single and k=='wphase':continue
        a('weight_'+k,t+' · 相对权重',w[i])
    for k,(t,w) in list(channels.items())[:4]:
        if not new and k=='tele_SH' or single and k=='wphase':continue
        group(t)
        file('file_'+k,'观测文件',{'tele':['Tele/ob_tele_P.mat','ob_tele.mat','ob_telewenchuan.mat'][i],'tele_SH':'Tele/ob_tele_SH.mat','sm':['StrongMotion/ob_sm.mat','example-2016NZ/sm_nz2016.mat','ob_smwcsnew.mat'][i],'wphase':'ob_WphasewenchuanLHnews0.5.mat'}[k])
        switch('ifcalg_'+k,'重新计算格林函数',int(single))
        file('_cache_'+k,'预计算缓存','' if single or (new and k in ('sm','wphase')) else 'obg_'+k+'.mat')
        if k!='tele_SH':a('gpath_'+k,'格林函数目录','example-2016NZ/Green_'+k+'_NZ/green_func' if single else '','dir')
        if k=='sm' and new:
            a('_tra','平动频带 / Hz',[.02,.1])
            a('_rot','转动频带 / Hz',[.01,.1])
            switch('isdis_sm_tra','平动位移')
            switch('isdis_sm_rot','转动位移',0)
        else:a('band_'+k,'滤波频带 / Hz',[.0017,.01] if k=='wphase' else [.02,.1] if k=='sm' else [.01,.1 if new else .15])
        switch('timeshift_'+k,'时移校正',int(not (new and k=='wphase')))
        if new and k!='sm':switch({'tele':'isdis_telep','tele_SH':'isdis_telesh','wphase':'isdis_wphase'}[k],'位移记录',int(k!='wphase'))
        if k=='tele':
            a('teletp','远震计算方式',int(not single),['震源路径近似','逐子断层计算'])
            switch('ifastf','视震源时间函数',0)
            a('weightastf','时间函数权重',0 if new else .1)
        if k=='wphase':
            a('wphasetp','W 相计算方式',1,['震源路径近似','逐子断层计算'])
            if new:file('_obc','补充数据 · obc 和 G2')
    group('地表形变')
    if new:file('file_static_gnss','静态 GNSS','Insar/gnss_static_selected_V1.mat')
    file('file_gps','GPS','example-2016NZ/gps.mat' if single else 'gps.mat')
    file('file_insar','InSAR',['Insar/insar_v4.mat','example-2016NZ/insar.mat','insar.mat'][i])
    return out

def flat(i):return {k:(t,v,b) for page in fields(i).values() for k,t,v,b in page}
def defaults(i):return {k:v for k,(_,v,_) in flat(i).items()}
