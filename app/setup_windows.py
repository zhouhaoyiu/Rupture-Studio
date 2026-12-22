"""Build a separate executable in the user's default WSL2 distribution."""
import os,sys,subprocess
from pathlib import Path
from PySide6.QtWidgets import QApplication,QFileDialog
from PySide6.QtGui import QFont
def main():
    app=QApplication([])
    font=QFont()
    font.setFamilies(['Times New Roman','SimSun'])
    app.setFont(font)
    path=QFileDialog.getExistingDirectory(None,'选择自己的 CGFD3D 源码目录（包含 Makefile、forward、lib 和 media）')
    if not path:return
    if not (Path(path)/'forward'/'sv_curv_col_el.c').exists():
        raise ValueError('目录中未找到 CGFD3D 源码。')
    def linux(f):return subprocess.check_output(['wsl.exe','--exec','wslpath','-a','-u',str(f)],encoding='utf8').strip()
    build=linux(Path(__file__).resolve().with_name('build_solver.py'))
    src=linux(path)
    home=subprocess.check_output(['wsl.exe','--exec','printenv','HOME'],encoding='utf8').strip()
    if not home.startswith('/'):raise ValueError('请检查 WSL2 默认发行版。')
    out=home+'/CGFD3D-Desk/bin'
    print('将在默认 WSL 发行版中编译自由表面修正版，原始源码保持不变。目标目录为',out)
    subprocess.run(['wsl.exe','--exec','python3',build,src,out],check=True)
    print('完成。请启动 RuptureStudio.exe 并在 CGFD3D 联动窗口检测环境。')
if __name__=='__main__':
    try:main()
    except Exception as e:
        print(str(e))
        print('请检查 WSL2、源码版本和依赖。Ubuntu 的安装命令见使用指南。')
        sys.exit(1)
