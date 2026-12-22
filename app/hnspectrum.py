"""Huining controlled experiment. G is the displacement for 1 m on a 1 km^2 cell."""
from pathlib import Path
import csv,hashlib,json
import numpy as np
from scipy.linalg import blas
from scipy.linalg import solve as linear_solve
def positive(H,b):
 # Pivot active constraints until primal and dual feasibility both hold.
 n=len(b);x=np.zeros(n);free=np.zeros(n,bool)
 for step in range(5*n):
  err=b-np.einsum('ij,j->i',H,x)
  if np.max(err[~free],initial=0)<1e-11:return x
  free[np.argmax(np.where(free,-np.inf,err))]=True
  for _ in range(n):
   z=np.zeros(n);z[free]=linear_solve(H[np.ix_(free,free)],b[free],assume_a='pos',check_finite=True)
   if np.min(z[free],initial=0)>=0:
    x=z;break
   neg=free&(z<0)
   alpha=np.min(x[neg]/(x[neg]-z[neg]))
   x+=alpha*(z-x);free[x<1e-14]=False;x[~free]=0
 raise ArithmeticError('nonnegative solve failed')
from scipy.io import loadmat,savemat
def mat(p):return loadmat(p,simplify_cells=True)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rows(p):
 with open(p,encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def csvout(p,h,r):
 with open(p,'w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(h.split());w.writerows(r)
def energy(a):return np.square(a).sum(0)
def scores(a,b):
 n=a.shape[1]//3
 e=energy(a);v=energy(b);d=energy(a-b)
 return [d.sum()/e.sum(),np.mean(d/e),np.sqrt(v.sum()/e.sum()),np.median((a*b).sum(0)/np.sqrt(e*v)),np.sum(d.reshape(3,n).sum(0)<e.reshape(3,n).sum(0))]
def stats(a,b):
 n=a.shape[1]//3
 fun=lambda x:energy(x).reshape(3,n).sum(0)
 return fun(a-b)/fun(a),np.sqrt(fun(b)/fun(a))
def transfer(vs,kind):
 # SH incidence. Compare surface response to outcrop with original rock.
 # exp(+i*w*t), state [displacement, shear stress/(i*w)] propagated down.
 w=np.fft.rfftfreq(512,.5)[:,None]*(2*np.pi)
 z=np.ones((1,len(vs)))
 if kind=='none':return np.ones((len(w),len(vs)),complex)
 if kind=='top':rock=(1.07,2.11)
 else:rock=(2.7716,2.5187)
 def prop(layers):
  u=z+0j;t=0
  for depth,v,rho in layers:
   # 3% positive loss, real part fixes vertical propagation time.
   V=v*(1+.03j);c=np.cos(w*depth/V);s=1j*np.sin(w*depth/V)
   u,t=u*c+t*s/(rho*V),u*s*rho*V+t*c
  return 1/(u+t/(rock[0]*rock[1]))
 stack=[(.03,vs[None,:]/1000.,2.11)]
 if kind=='sed':stack.append((.47,1.07,2.11))
 if kind=='top':
  # Replace only upper 30 m of the already modelled 500 m sediment layer.
  return prop(stack+[(.47,*rock)])/prop([(.5,*rock)])
 return prop(stack)*np.exp(1j*w*(sum(a[0] for a in stack)/rock[0]))
def apply(g,T):
 n=T.shape[1];out=g.copy()
 for c in range(2):
  a=slice(c*n,c*n+n)
  tf=T if out.ndim==2 else T[:,:,None]
  out[:,a]=np.fft.irfft(np.fft.rfft(g[:,a],512,axis=0)*tf,axis=0)[:120]
 return out
def conv(g,r):
 y=np.zeros(g.shape[:2])
 for j,sl in enumerate(r[:120]):
  if sl.any():y[j:]+=np.einsum('tcj,j->tc',g[:120-j],sl)
 return y
def solve(o,g,x,mode):
 ix=x['ix'].astype(int)-1;c=int(x['source'][0])+134
 dx=abs(ix%15-c%15);dy=abs(ix//15-c//15)
 dst=np.hypot(dx,dy)
 edge=np.hypot(np.maximum(dx-.5,0),np.maximum(dy-.5,0))
 vs=np.interp(x['depth'],x['earth'][:,0],x['earth'][:,2])
 v=3 if mode in ['ls','no_reg'] else .8*vs
 w=energy(o)**(-.25)
 if mode not in ['ls','no_reg']:w=np.tile(energy(o).reshape(3,-1).sum(0)**(-.375),3)
 w/=np.linalg.norm(o*w)
 start=(edge[None,:]/v+np.arange(5)[:,None]*.5).ravel()
 pulse=np.maximum(0,1-abs(np.arange(25)[:,None]*.5-start)/.5)
 pulse/=pulse.sum(0)
 ids=np.tile(np.arange(len(ix)),5)
 F=np.zeros((120,len(w),len(ids)))
 for j,p in enumerate(pulse):
  sel=p>0
  if sel.any():F[j:,:,sel]+=g[:120-j,:,ids[sel]]*p[sel]
 F*=w[None,:,None];F=F.reshape(-1,len(ids))
 H=blas.dsyrk(1,F,trans=1,lower=1)
 pen=np.median(H.diagonal())*(1+(dst[ids]/3)**2)*(1e-8 if mode=='no_reg' else 1.)
 H[np.diag_indices_from(H)]+=pen
 H=H+np.tril(H,-1).T
 b=o*w;target=b.copy()
 def fit(target):
  rhs=np.einsum('tj,t->j',F,target.ravel())
  sl=positive(H,rhs)
  gradient=np.einsum('tj,t->j',F,np.einsum('tj,j->t',F,sl))+pen*sl-rhs
  assert np.isfinite(sl).all() and np.max(abs(np.minimum(sl,gradient)))<1e-7
  return sl,np.einsum('tj,j->t',F,sl).reshape(b.shape)
 alpha=1/3 if mode=='joint' else 0
 amp=abs(np.fft.rfft(b,axis=0))
 loss=[]
 for step in range(26):
  sl,y=fit(target)
  Y=np.fft.rfft(y,axis=0)
  spec=np.fft.irfft(amp*np.exp(1j*np.angle(Y)),axis=0)
  loss.append((1-alpha)*np.square(y-b).sum()+alpha*np.square(y-spec).sum()+np.sum(pen*sl**2))
  if not alpha or (step>=2 and abs(loss[-1]-loss[-2])<1e-8):break
  target=(1-alpha)*b+alpha*spec
 assert np.max(np.diff(loss),initial=0)<1e-9 and min(sl)>=0 and max(sl)>0
 r=np.sum((pulse*sl).reshape(25,5,len(ix)),axis=1)
 assert np.linalg.norm(y-conv(g,r)*w)<1e-9
 return r,loss,v
def selectstations(a,idx):return a.reshape(120,3,-1,*a.shape[2:])[:,:,idx].reshape(120,-1,*a.shape[2:])
def modelmoment(r,x):return float(np.sum(r*x['miu'][x['ix']-1])*1e6)
def mw(m):return (np.log10(m)-9.1)*2/3
def write_mat(a,x,r,path,mode):
 d={k:a[k] for k in 'mm loca refEpi refDepth srate grid gridsize mag flh Dname Event ob tag plane foldID'.split()}
 d.update({k:x[k] for k in 'fault source locasub locadep miu earth epi depth'.split()})
 n=len(x['miu'])
 h=np.zeros((256,n));h[:25]=r['hist'][:,:,0]*3e16
 slip=h.sum(0)/3e16
 model=np.column_stack([x['locasub'],x['locadep'],np.ones((n,2)),np.tile(x['fault'],(n,1)),slip,np.pad(h.T,((0,0),(0,1)))/10.**np.floor(np.log10(h.max()))])
 moment=r['moment']
 assert abs(1-np.sum(slip*x['miu'])*1e6/moment)<1e-10
 d.update(siteVs30=a['vs'],siteNames=a['names'],method='Huining 20 HN, joint waveform + amplitude, '+mode,physicalMode=mode,foldHistory=r['hist'],substf=h,stf=h.sum(1),slip_model=model,slip=slip.reshape((15,19),order='F'),Moment=moment,mw=mw(moment),syn=r['fit'],holdout=r['cv'],rock=r['raw'],ruptureSpeed=r['speed'])
 for name,z in [('fit',r['fit']),('cv',r['cv'])]:
  err=scores(a['ob'],z)
  d.update(dict(zip(('ratio','equal') if name=='fit' else ('cvRatio','cvEqual'),err[:2])))
 savemat(str(path),d,oned_as='column',do_compression=True)
 return d
import shutil
HASH='4ffa44384ad9def5e6cb27b57bd9258ef8a77ceb3a7659a3b7db258dd1befc49'

def verify_directory(root):
    kit=Path(root)/'复算'
    p=kit/'hashes.json'
    if not p.is_file() or sha(p)!=HASH:
        raise ValueError('请选择已解压的“会宁振幅复算”目录。')
    for name,value in json.loads(p.read_text(encoding='utf-8')).items():
        if not (kit/name).is_file() or sha(kit/name)!=value:
            raise ValueError('实测输入或预计算格林函数不完整。请核对 '+name)
    return kit

def invert_event(kit,i,progress=lambda x:None):
    a=mat(kit/'input.mat')
    a['plane']=i
    obs=a['ob']
    cv=np.zeros_like(obs)
    hist=np.zeros((25,285,6))
    site=transfer(a['vs'][:20],'sh30')
    for f,key in enumerate(a['keys']):
        progress(f"节面 {i}  ·  "+('20 站联合反演' if f==0 else f'第 {f} / 5 折，留出 4 站'))
        x=mat(kit/f'base{i}_{key}.mat')
        train=a['foldID']!=f
        g=x['G']
        z=apply(g,site)
        r,loss,speed=solve(selectstations(obs,train),selectstations(z,train),x,'joint')
        hist[:,x['ix']-1,f]=r
        raw=conv(g,r)
        est=apply(raw,site)
        if f==0:
            ref=x
            res=dict(r=r,fit=est,raw=raw,moment=modelmoment(r,x),speed=speed,loss=loss)
        else:
            mask=np.tile(~train,3)
            cv[:,mask]=est[:,mask]
    res.update(cv=cv,hist=hist)
    return a,ref,res

def run(root,d,selected,progress=lambda x:None):
    kit=verify_directory(root)
    for i in (1,2):
        a,x,res=invert_event(kit,i,progress)
        path=Path(d)/f'plane{i}.mat'
        model=write_mat(a,x,res,path,'sh30')
        progress(f"节面 {i}  ·  Mw {model['mw']:.3f}  ·  本组误差 {model['ratio']:.2%}  ·  五折留站误差 {model['cvRatio']:.2%}")
    if selected not in (1,2):raise ValueError('节面无效')
    shutil.copyfile(Path(d)/f'plane{selected}.mat',Path(d)/'answer.mat')
    progress('固定候选位置与预计算格林函数。已完成两节面非负反演及逐站留出检验。')

def correct(syn,sta,r):
    if str(r.get('physicalMode',''))!='sh30':return syn
    if [str(q).strip() for q in r['siteNames']]!=[q['station'] for q in sta]:
        raise ValueError('场地参数和台站表不匹配。')
    v=np.asarray(r['siteVs30'],float).ravel()
    if v.shape!=(144,) or not np.all(np.isfinite(v)&(v>0)):raise ValueError('场地参数异常。')
    return apply(syn,transfer(v,'sh30'))
