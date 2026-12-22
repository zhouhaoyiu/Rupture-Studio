"""Interactive projected grid and Matplotlib views (velocity outputs in SI)."""
import math
from PySide6.QtCore import Signal,Qt,QTimer
from matplotlib import rcParams, font_manager
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.collections import PolyCollection,LineCollection
import numpy as np
import model

def fonts():
    rcParams.update({'font.family':['Times New Roman','SimSun'],'font.size':11,
                     'axes.unicode_minus':False,'axes.spines.top':False,'axes.spines.right':False,
                     'axes.edgecolor':'#d4e0e6','axes.labelcolor':'#52677c','xtick.color':'#556c80',
                     'ytick.color':'#556c80','figure.facecolor':'white','savefig.facecolor':'white',
                     'axes.formatter.useoffset':False})
    for name in rcParams['font.family']:
        font_manager.findfont(name,fallback_to_default=False)

sea=LinearSegmentedColormap.from_list('surface',['#22888e','#36a79d','#73c9a6','#bddfa7','#f2e7a9'])
heat=LinearSegmentedColormap.from_list('vel',['#172c66','#236cb4','#68c0d3','#f6f8fa','#ffc17b','#e85f3a','#9f1734'])
ink='#233e55'
def marks(ax,p,position,top=False):
    xy=np.array([r[1:3] for r in p['stations']])
    xs,ys=position(xy[:,0],xy[:,1])
    ax.scatter(xs,ys,s=(94 if top else 78) if len(xy)<=32 else 26,marker='v',color='#162f55',edgecolors='white',lw=1.2,zorder=7)
    for n,(name,i,j,k) in enumerate(p['stations'][:24]):
        x,y=xs[n],ys[n]
        if len(xy)<=24:
            left=x<position(p['sx'],p['sy'])[0]
            ax.annotate(name,(x,y),xytext=(-7 if left else 7,6),ha='right' if left else 'left',textcoords='offset points',color=ink,fontsize=10,
               fontweight='bold',bbox=dict(boxstyle='round,pad=0.13',facecolor='white',alpha=.88,edgecolor='none'),zorder=8)
    x,y=position(p['sx'],p['sy'])
    ax.scatter(x,y,s=190,marker='*',color='#ef6339',edgecolors='white',lw=1.1,zorder=9)

class Canvas(FigureCanvasQTAgg):
    def __init__(self):
        super().__init__(Figure(figsize=(5.4,4.8),dpi=100))
        self.setMinimumSize(260,210)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
    def axis(self):
        self.figure.clear()
        return self.figure.add_subplot(111)

class Terrain(Canvas):
    picked=Signal(int,int)
    def __init__(self):
        super().__init__()
        self.angle=33.
        self.pitch=31.
        self.zoom=1.
        self.pan=np.zeros(2)
        self.origin=None
        self.plan=False
        self.p=None
        self.redraw=QTimer(self,interval=20,singleShot=True)
        self.redraw.timeout.connect(self.refresh)
        for key,fn in [('button_press_event',self.start),('button_release_event',self.stop),('motion_notify_event',self.move),('scroll_event',self.scroll)]:
            self.mpl_connect(key,fn)
    def refresh(self):
        if self.p is not None:self.draw_model(self.p,self.plan)
    def view(self,angle=33,pitch=31):
        self.angle,self.pitch=angle,pitch
        self.zoom=1.
        self.pan[:]=0
        self.origin=None
        self.refresh()
    def scale(self,fac):
        self.zoom=min(8,max(.45,self.zoom*fac))
        self.refresh()
    def scroll(self,e):
        if self.plan or not self.p:return
        self.scale(1.15**np.clip(e.step,-2,2))
    def start(self,e):
        if not self.p:return
        if not self.plan and e.dblclick:return self.view()
        if self.plan:
            if not e.inaxes or e.button!=1:return
            i,j=round(e.xdata),round(e.ydata)
            if 0<=i<self.p['nx'] and 0<=j<self.p['ny']:self.picked.emit(i,j)
        else:
            pan=e.button!=1 or e.key=='shift'
            self.origin=(e.x,e.y,self.angle,self.pitch,self.pan.copy(),pan,self.figure.axes[0].transData.inverted())
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
    def stop(self,e):
        if self.origin:
            self.origin=None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
    def move(self,e):
        if self.origin and not self.plan:
            x,y,a,b,offset,pan,tr=self.origin
            if pan:self.pan=offset+tr.transform((x,y))-tr.transform((e.x,e.y))
            else:
                self.angle=(a+.37*(e.x-x)/self.device_pixel_ratio)%360
                self.pitch=np.clip(b-.29*(e.y-y)/self.device_pixel_ratio,5,89.9)
            if not self.redraw.isActive():self.redraw.start()
    def draw_model(self,p,plan=False):
        self.p=p
        self.plan=plan
        ax=self.axis()
        nx,ny,h=p['nx']-1,p['ny']-1,p['dx']
        i,j=np.meshgrid(np.linspace(0,nx,64),np.linspace(0,ny,64))
        z=model.surface(p,i,j)
        zmin=float(z.min()) if p['terrain']=='csv' else 0.
        zmax=max(float(z.max())-zmin,1e-5) if p['terrain']=='csv' else max(p['height'],1e-5)
        z=z-zmin
        if plan:
            self.figure.subplots_adjust(left=.115,right=.95,bottom=.15,top=.94)
            ax.pcolormesh(i,j,z,shading='gouraud',cmap=sea,vmin=-.16*zmax,vmax=zmax)
            if np.ptp(z)>1e-9:ax.contour(i,j,z,levels=8,colors='white',alpha=.5,linewidths=.55)
            a=p['absorb']
            ax.plot([a,nx-a,nx-a,a,a],[a,a,ny-a,ny-a,a],'--',lw=1.1,color='white')
            ax.set(xlim=(0,nx),ylim=(0,ny),xlabel='X  /  网格索引',ylabel='Y  /  网格索引')
            ax.grid(alpha=.28,color='white')
            ax.set_aspect('equal',adjustable='box')
            marks(ax,p,lambda x,y:(x,y),True)
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            if not self.origin:self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.figure.subplots_adjust(left=.01,right=.99,bottom=.01,top=.99)
            ax.axis('off')
            a=math.radians(self.angle)
            c,s=np.cos(a),np.sin(a)
            # Isometric schematic. X,Y axes to scale. Compress depth and expand relief.
            span=max(nx,ny)
            pitch=math.radians(self.pitch)
            depth=min(.48,max(.15,(p['nz']-1)/span*.48))*math.cos(pitch)
            relief=min(.17,zmax/(span*h)*4.5)*math.cos(pitch)
            def loc(x,y):
                u,v=(x-nx/2)/span,(y-ny/2)/span
                return c*u+s*v,(-s*u+c*v)*math.sin(pitch)
            def place(x,y):
                u,v=loc(x,y)
                return u,v+relief*(model.surface(p,x,y)-zmin)/zmax
            corners=[(0,0),(nx,0),(nx,ny),(0,ny)]
            X,Y=loc(i,j)
            H=Y+relief*z/zmax
            for k in range(5):
                edge=[loc(x,y) for x,y in corners]
                ax.fill([x for x,y in edge],[y-depth-.014-.009*k for x,y in edge],color='#234866',alpha=.03,lw=0)
            for l,(x,y) in enumerate(corners):
                u,v=corners[(l+1)%4]
                if loc((x+u)/2,(y+v)/2)[1]>1e-9:continue
                xi,yi=np.linspace(x,u,48),np.linspace(y,v,48)
                xx,base=loc(xi,yi)
                _,top=place(xi,yi)
                if np.ptp(xx)<1.e-5:continue
                left=xx.mean()<0
                walls=['#96c3c9','#74a7b7','#588aa3','#416b88'] if left else ['#7cabb8','#57869e','#3e6b88','#2f5470']
                b=base-depth
                def curve(t):return (1-t)*top+t*b
                for n in range(4):
                    ax.fill(np.r_[xx,xx[::-1]],np.r_[curve(n/4),curve((n+1)/4)[::-1]],color=walls[n],lw=0)
                lines=[np.column_stack((xx,curve(t))) for t in np.linspace(0,1,13)]
                lines.extend([[(xx[r],top[r]),(xx[r],b[r])] for r in range(0,48,3)])
                ax.add_collection(LineCollection(lines,lw=.48,colors='white',alpha=.31))
                angle=math.degrees(math.atan2(b[-1]-b[0],xx[-1]-xx[0]))
                angle=(angle+90)%180-90
                axis='X' if y==v else 'Y'
                label=f'{axis}   {(nx if y==v else ny)*h/1000:.2f} km'
                ax.text(xx.mean()+(-.034 if left else .034),b.mean()-.060,label,ha='center',va='center',rotation=angle,color=ink,fontsize=10.5)
            ax.pcolormesh(X,H,z,shading='gouraud',cmap=sea,vmin=-.16*zmax,vmax=zmax,zorder=3)
            mesh=[np.column_stack((x,y)) for x,y in zip(X[::3],H[::3])]
            mesh+=[np.column_stack((x,y)) for x,y in zip(X.T[::3],H.T[::3])]
            ax.add_collection(LineCollection(mesh,lw=.55,colors='white',alpha=.4,zorder=4))
            if np.ptp(z)>1e-9:ax.contour(X,H,z,levels=8,colors='#196b72',alpha=.4,linewidths=.55,zorder=5)
            marks(ax,p,place)
            x,y=place(p['sx'],p['sy'])
            bottom=y-(depth+y-loc(p['sx'],p['sy'])[1])*p['sz']/(p['nz']-1)
            ax.plot([x,x],[y,bottom],color='#e45932',ls=':',lw=1.5,zorder=6)
            ax.scatter(x,bottom,color='#f57843',s=24,zorder=6,edgecolors='white',lw=.7)
            ax.set_aspect('equal')
            # Keep a fixed world scale during rotation.
            r=.76/self.zoom
            aspect=self.figure.bbox.width/max(self.figure.bbox.height,1.)
            center=self.pan[1]-depth*.5
            ry=r/max(1,min(1.42,aspect))
            rx=r*max(1,aspect/1.42)
            ax.set_xlim(self.pan[0]-rx,self.pan[0]+rx)
            ax.set_ylim(center-ry,center+ry)
            ax.text(.012,.982,f"{self.angle:.0f}°  /  {self.pitch:.0f}°      {self.zoom:.0%}",transform=ax.transAxes,va='top',color=ink,fontsize=9,zorder=15,bbox=dict(facecolor="white",alpha=.9,edgecolor="none"))
        self.draw_idle()

class Trace(Canvas):
    def draw_wave(self,t,v,name):
        self.figure.clear()
        self.figure.subplots_adjust(left=.112,right=.97,bottom=.124,top=.93,hspace=.45)
        axes=self.figure.subplots(3,sharex=True)
        for ax,y,key,color in zip(axes,v,('Vx','Vy','Vz'),('#087f84','#3e60ac','#ca542d')):
            ax.axhline(0,color='#bed0d8',lw=.7)
            ax.plot(t,y*1000,lw=1.35,color=color)
            ax.fill_between(t,y*1000,0,alpha=.075,color=color)
            ax.set_xlim(t[0],t[-1])
            ax.set_ylabel('mm/s')
            ax.set_title(name+'     '+key,loc='left',fontweight='bold',color=color,fontsize=12,pad=4)
            ax.set_title(f'峰值   {max(abs(y))*1000:.5g} mm/s',loc='right',fontsize=10.5,color=ink,pad=5)
            ax.grid(ls=':',color='#d5e2e8',lw=.8)
            ax.tick_params(labelsize=10)
        axes[-1].set_xlabel('时间  /  s')
        self.draw_idle()

class Field(Canvas):
    def setup(self,p,data,comp,vmax):
        ax=self.axis()
        self.figure.subplots_adjust(left=.13,right=.86,bottom=.125,top=.92)
        a=data*1000
        scale=p['sample']*p['dx']/1000
        lim=(vmax*1000 if vmax else 1.)
        self.im=ax.imshow(a,cmap=heat,vmin=-lim,vmax=lim,origin='lower',
            interpolation='nearest',extent=(-.5*scale,(a.shape[1]-.5)*scale,-.5*scale,(a.shape[0]-.5)*scale))
        self.figure.colorbar(self.im,ax=ax,shrink=.90,pad=.045,label=comp+'  /  mm/s')
        marks(ax,p,lambda x,y:(x*p['dx']/1000,y*p['dx']/1000),True)
        ax.set(xlabel='X  /  km',ylabel='Y  /  km')
        self.title=ax.set_title('',color=ink,pad=10)
    def frame(self,t,z,auto=False):
        self.im.set_data(z*1000)
        if auto:
            lim=float(np.max(abs(z)))*1000 or 1.
            self.im.set_clim(-lim,lim)
        self.title.set_text(f'地表速度     t = {t:.5g} s')
        self.draw_idle()
