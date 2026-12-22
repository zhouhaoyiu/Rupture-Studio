"""Rigid 3-D orthographic projection of ENU subfault geometry on a fixed canvas."""
from matplotlib.collections import PolyCollection
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize
from matplotlib.patches import FancyArrowPatch
from dataio import np,vec,enu
from matplotlib.backend_bases import MouseButton

class FaultView:
    def __init__(self,cv,r,values,cmap,limit,preset):
        self.cv=cv
        fig=cv.figure
        fig.set_layout_engine('none')
        ax=self.ax=fig.add_axes([.015,.115,.865,.81])
        ax.set_axis_off()
        fc=r['faultCenter']
        ep=vec(r.get('epi',fc[:,:2].mean(axis=0)))
        def local(p):
            x,y=enu(p[:,0],p[:,1],ep)
            return np.c_[x/1000,y/1000,-p[:,2]]
        self.cmap=cmap;self.limit=limit
        edge=r.get('faultEdge')
        if np.shape(edge)==(len(fc),4,3):
            pts=local(edge.reshape(-1,3)).reshape(-1,4,3)[:,[0,1,3,2]]
        elif 'idsMomentRate' in r and fc.shape[1]>=5 and np.size(r.get('gridsize'))==2:
            # IDS provides centre, strike and dip. Sizes are dip then strike.
            s,d=np.deg2rad(fc[:,3:5]).T
            dy,dx=vec(r['gridsize'])
            u=np.c_[np.sin(s),np.cos(s),np.zeros(len(s))]*dx/2
            v=np.c_[np.cos(s)*np.cos(d),-np.sin(s)*np.cos(d),-np.sin(d)]*dy/2
            pts=local(fc)[:,None,:]+np.stack([-u-v,u-v,u+v,-u+v],axis=1)
        else:pts=local(fc)[:,None,:]
        if len(pts)!=len(values) or not np.isfinite(pts).all():raise ValueError('子断层坐标与滑移量不匹配')
        self.polys=pts.shape[1]>1
        self.centers=pts.mean(axis=1)
        p=pts.reshape(-1,3)
        hi,lo=p.max(0),p.min(0)
        self.xyz=pts-(lo+hi)*.5
        self.radius=max(float(np.linalg.norm(self.xyz.reshape(-1,3),axis=1).max()),.1)
        # Best fitting plane normal, with a deterministic orientation.
        normal=np.linalg.svd(p-p.mean(0),full_matrices=False)[2][-1]
        if normal[2]<-1e-7 or (abs(normal[2])<=1e-7 and normal[1]>0):normal=-normal
        self.normal=normal
        a=np.degrees(np.arctan2(normal[1],normal[0]));el=np.degrees(np.arcsin(np.clip(normal[2],-1,1)))
        self.home=[(28.,-68.),(90.,-90.),(0.,-90.),(0.,0.),(max(0.,el),a)][preset]
        self.mesh=PolyCollection([],edgecolors='#ffffff65',linewidths=.3) if self.polys else ax.scatter([],[],s=28)
        if self.polys:ax.add_collection(self.mesh,autolim=False)
        fig.colorbar(ScalarMappable(norm=Normalize(0,limit),cmap=cmap),cax=fig.add_axes([.903,.235,.014,.54]),label='滑移 / m')
        color='#365776'
        self.readout=fig.text(.026,.956,'',va='center',color=color,fontsize=10)
        lo[np.abs(lo)<.05]=0;hi[np.abs(hi)<.05]=0
        self.bounds=fig.text(.026,.05,'     '.join(f'{t}  {lo[i]:.1f} ~ {hi[i]:.1f}' for i,t in enumerate(['东','北','高程']))+'  km',va='center',color=color,fontsize=9.5)
        self.warning=fig.text(.86,.956,'',ha='right',va='center',fontsize=10,color='#ad481c')
        self.bar,=ax.plot([],[],lw=2.1,c=color,solid_capstyle='butt',zorder=5)
        self.length=ax.text(0,0,'',fontsize=9.5,ha='center',color=color,va='bottom',zorder=6)
        self.triad=[]
        for txt,c in zip(['东','北','上'],['#bd4927','#007976','#284f8f']):
            arrow=FancyArrowPatch((0,0),(0,0),mutation_scale=10,arrowstyle='-|>',color=c,lw=1.5,zorder=5)
            ax.add_patch(arrow)
            self.triad.append((arrow,ax.text(0,0,txt,ha='center',va='center',color=c,fontsize=10,zorder=5)))
        self.rgb=cmap(values/limit);self.events=[]
        for ev,fn in [('button_press_event',self.press),('motion_notify_event',self.move),('button_release_event',self.release),('resize_event',self.resize),('figure_leave_event',self.leave)]:
            self.events.append(cv.mpl_connect(ev,fn))
        self.reset()
    def detach(self):
        self.drag=None
        for cid in self.events:self.cv.mpl_disconnect(cid)
        self.events.clear()
    def reset(self):
        self.drag=None;self.elev,self.azim=self.home
        self.scale=1.;self.pan=np.zeros(2)
        self.resize()
    def rotation(self,view=None):
        a,e=np.deg2rad([self.azim,self.elev] if view is None else view[::-1])
        ca,sa,ce,se=np.cos(a),np.sin(a),np.cos(e),np.sin(e)
        return np.array([[-sa,ca,0.],[-ca*se,-sa*se,ce],[ca*ce,sa*ce,se]])
    def resize(self,ev=None):
        self.drag=None
        w,h=np.maximum([self.ax.bbox.width,self.ax.bbox.height],1.)
        # Fixed radius for an entire drag. Never rescale according to the
        # projected extrema or to the bounding boxes of rotating labels.
        self.width=w;self.height=h
        extent=np.max(np.abs(self.xyz@self.rotation(self.home).T),axis=(0,1))
        self.px=min(.42*w/max(extent[0],.38*self.radius),.42*h/max(extent[1],.38*self.radius),.93*h/self.radius)
        self.ax.set_xlim(-w/2,w/2);self.ax.set_ylim(-h/2,h/2)
        self.bounds.set_fontsize(max(6.5,min(w/self.cv.figure.dpi*1.45,9.5)))
        self.render()
    def press(self,e):
        self.drag=None
        if e.inaxes is not self.ax:return
        if e.dblclick:self.reset();return
        if e.button not in (MouseButton.LEFT,MouseButton.RIGHT,MouseButton.MIDDLE):return
        move=e.button!=MouseButton.LEFT or 'shift' in (e.key or '')
        self.drag=(move,e.x,e.y,self.azim,self.elev,self.pan.copy(),e.button)
    def release(self,e):self.drag=None
    def leave(self,e):
        if not getattr(e,'buttons',None):self.drag=None
    def move(self,e):
        if self.drag is None:return
        move,x,y,a,el,pan,button=self.drag
        if getattr(e,'buttons',None) is not None and button not in e.buttons:
            self.drag=None;return
        dx,dy=e.x-x,e.y-y
        if move:self.pan=pan+[dx,dy]
        else:
            self.azim=a-dx*195/self.width
            self.elev=float(np.clip(el-dy*135/self.height,-90,90))
        self.render()
    def scroll(self,e):
        if e.inaxes is not self.ax or not e.step or self.drag:return
        new=float(np.clip(self.scale*1.14**np.clip(e.step,-3,3),.15,16))
        p=np.array([e.xdata,e.ydata])
        self.pan=p-(p-self.pan)*(new/self.scale);self.scale=new;self.render()
    def update_values(self,values):
        self.rgb=self.cmap(values/self.limit)
        self.mesh.set_facecolors(self.rgb[self.order])
        self.cv.draw_idle()
    def render(self):
        m=self.rotation()
        # Painter's order, farthest first. Keep the original cells and IDs.
        rotated=self.xyz@m.T
        self.order=np.argsort(rotated[:,:,2].mean(1),kind='stable')
        scale=self.px*self.scale
        xy=rotated[self.order,:,:2]*scale+self.pan
        if self.polys:self.mesh.set_verts(xy)
        else:self.mesh.set_offsets(xy[:,0,:])
        self.mesh.set_facecolors(self.rgb[self.order])
        self.readout.set_text(f'方位  {(90-self.azim)%360:.0f}°     仰角  {self.elev:.0f}°     缩放  {self.scale:.2f}×')
        self.warning.set_text('接近侧边，试试正对断层' if self.width/self.cv.figure.dpi>5 and abs(self.normal@m[2])<.05 else '')
        w,h=self.width,self.height
        unit=min(w/16,h/7,self.cv.figure.dpi*.42)
        base=np.array([-.5*w+1.65*unit,.5*h-1.65*unit])
        used=[]
        for (arr,label),v in zip(self.triad,m[:2,:].T):
            tip=base+v*unit
            ok=np.linalg.norm(v)>.24 and not any(np.linalg.norm(v-x)<.47 for x in used)
            arr.set_visible(ok);label.set_visible(ok)
            if ok:used.append(v)
            arr.set_positions(base,tip);label.set_position(base+1.36*unit*v)
        mag=.15*w/scale;step=10**np.floor(np.log10(mag))
        km=step*max(k for k in (1,2,5,10) if k<=mag/step+1e-10)
        u=.475*w;v=-.46*h
        self.bar.set_data([u-km*scale,u],[v,v])
        self.length.set_position((u-km*scale/2,v+.012*h));self.length.set_text(f'{km:g} km')
        self.cv.draw_idle()
