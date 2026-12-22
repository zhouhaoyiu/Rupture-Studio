"""Build an isolated CGFD3D solver from the user's local, authorized source tree.
No in-place source changes. Only patch the known five-point surface stencil variant.
Requires Python 3, Open MPI, make, C/C++ compiler and nc-config on macOS/WSL.
"""
import re, subprocess, sys, shutil, json, hashlib, os, tempfile
from pathlib import Path

def fix(text):
    # The free surface is at k = nk2. A mirrored point g layers above it uses
    # traction at nk2 - g, which can be outside this one-sided derivative's cache.
    for component,tx,ty,tz in [('x','Txx','Txy','Txz'),('y','Txy','Tyy','Tyz'),('z','Txz','Tyz','Tzz')]:
        pat=r'(?m)^\s*veczt\[n\] = 2\.0 \* T'+component+r'Src\[iptr2d\] - veczt\[n_free-\(n-n_free\)\];'
        rep="""
            /* Desk fix: mirror points outside the one-sided stencil directly. */
            int image_index = 2*n_free - n;
            float traction_image;
            if (image_index >= 0) {
                traction_image = veczt[image_index];
            } else {
                size_t m = (nk2 - (n - n_free)) * siz_slice + iptr2d;
                traction_image = jac3d[m] * (zt_x[m] * %s[m] + zt_y[m] * %s[m] + zt_z[m] * %s[m]);
            }
            veczt[n] = 2.0 * T%sSrc[iptr2d] - traction_image;""" % (tx,ty,tz,component)
        text,count=re.subn(pat,rep,text)
        if count!=1:
            raise ValueError('未找到匹配的自由表面公式。请核对源码版本，未改动原始文件。')
    return text

def build(src,dest):
    src=Path(src).resolve()
    dest=Path(dest).resolve()
    orig=src/'forward'/'sv_curv_col_el.c'
    raw=orig.read_bytes()
    fixed=fix(raw.decode())
    out='cgfd3d_surface_v1'
    if (dest/out).exists():
        raise FileExistsError('目标中已有同名程序，请另选目录。')
    prefix=subprocess.check_output(['nc-config','--prefix'],text=True).strip()
    libs=subprocess.check_output(['nc-config','--libs'],text=True).strip()
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='cgfd_build_') as temp:
        d=Path(temp)
        for part in ['lib','media','forward']:
            folder=d/part
            folder.mkdir()
            for f in (src/part).iterdir():
                if f.is_file() and f.suffix in ['.h','.c','.cpp','.hpp'] and not f.name.startswith('.'):
                    shutil.copyfile(f,folder/f.name)
        shutil.copyfile(src/'Makefile',d/'Makefile')
        (d/'forward'/orig.name).write_text(fixed)
        cmd=['make','-j4', 'NETCDFROOT='+prefix,
             'CPPFLAGS=-pipe -O3 -std=c++11 -I'+prefix+'/include -I./lib -I./forward -I./media',
             'LDFLAGS='+libs+' -lm']
        subprocess.run(cmd,cwd=d,check=True)
        exe=d/'main_curv_col_el_3d'
        meta=dict(patch='CGFD3D Desk surface mirror v1',source_file_sha256=hashlib.sha256(raw).hexdigest(),
            modified_file_sha256=hashlib.sha256(fixed.encode()).hexdigest(),
            binary_sha256=hashlib.sha256(exe.read_bytes()).hexdigest(),command=cmd)
        shutil.copy2(exe,dest/out)
        (dest/(out+'.json')).write_text(json.dumps(meta,indent=2))
    print(dest/out)
if __name__=='__main__':
    if len(sys.argv)!=3: sys.exit('python3 build_solver.py /path/to/CGFD3D /new/output/dir')
    build(*sys.argv[1:])
