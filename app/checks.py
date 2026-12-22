from pathlib import Path
from PySide6.QtWidgets import QMessageBox,QFileDialog
from PySide6.QtCore import Qt
import json,os
def ui_test(app,w,d):
    from charts import Inspect
    from fields import ROOT
    d=Path(d).absolute();d.mkdir(parents=True,exist_ok=True)
    errors=[]
    def bad(*a):errors.append(str(a[1:3]));print('error',errors[-1],flush=True)
    QMessageBox.warning=QMessageBox.critical=bad
    def grab(win,name):
        app.processEvents();app.processEvents()
        win.grab().save(str(d/(name+'.png')))
    v=w.viewer
    w.resize(1290,810)
    w.env['dest'].set(str(d))
    for kind in ['kinematic','static','ids','cfs']:
        w.sample(kind)
        for n in range(v.tabs.count()):
            v.tabs.setCurrentIndex(n);v.cv.draw();grab(w,kind+str(n))
            for ax in v.cv.figure.axes:
                for txt in ax.texts:
                    assert '不匹配' not in txt.get_text(),txt.get_text()
            if v.pick.count()>1:v.pick.setCurrentIndex(1);app.processEvents()
        if kind=='kinematic':
            v.tabs.setCurrentIndex(0);v.pick.setCurrentIndex(0);v.pos.setValue(26);grab(w,'movie')
            dialog=Inspect('结果矩阵',v.r,w);dialog.show();dialog.key.setCurrentText('faultEdge');grab(dialog,'table');dialog.close()
            w.go(3);grab(w,'link');w.bridge(True);app.processEvents();assert w.childrenCG[-1].page==5
            sub=w.childrenCG[-1];sub.studio.payload();grab(sub,'cg');sub.close()
    for i in range(5):
        w.mode.setCurrentIndex(i);w.go(1);grab(w,'form'+str(i))
        if i==3:
            from green import GreenView,Check43
            a=Check43(w);a.show();a.cv.draw();grab(a,"compare");a.close()
            from grn_editor import Builder
            if w.edits['pathg'].read():
                a=GreenView(w.edits['pathg'].read(),w);a.show();a.cv.draw();grab(a,'green')
                a.z.setCurrentIndex(0);a.slider.setValue(500);a.c.setCurrentIndex(9);a.cv.draw();a.close()
            f=w.edits['_inp'];a=Builder(f,f.read());a.show()
            assert a.read().size==2054400600
            for page in range(3):a.tabs.setCurrentIndex(page);grab(a,'editor'+str(page))
            a.close()
            import sys,platform
            if sys.platform=='darwin' and int(platform.mac_ver()[0].split('.')[0])>=26:
                from app import Task
                from spgrn import Input
                m=Input(f.read());m.depths=m.depths[21:22];m.values[1]=m.values[10]=31.75;m.values[3]=.25
                m.values[17:21]=[0,100,1,3]
                path=d/'native-test.inp';path.write_bytes(m.data())
                dest=d/'native';dest.mkdir(exist_ok=True)
                params=w.values();params.update(_inp=str(path),_build=1)
                job=Task(3,params,w.config(),dest);job.run()
                assert json.loads((dest/'status.json').read_text())['status']=='done'
                assert (dest/'green_func/grn_d43').stat().st_size==265812
        print(i,len(w.values()),flush=True)
        for bt in w.groups.buttons():bt.click();app.processEvents()
    from hncase import CaseDialog,locate_case
    assert (ROOT/'samples/run_hn_search.m').is_file() and (ROOT/'samples/run_hn_previous.m').is_file()
    case=locate_case()
    if (case/'plane1.mat').is_file():
        from dataio import readmat,history
        w.mode.setCurrentIndex(3);w.go(1)
        dlg=CaseDialog(w);dlg.show();grab(dlg,'huining');dlg.close()
        for ip in (1,2):
            r=readmat(case/f'plane{ip}.mat')
            assert max(history(r)[-1].values())<1e-9
            w.showdata(r,'会宁约束试算');v=w.viewer
            assert w.hnmode.currentIndex()==1
            if ip==1:
                w.go(3);grab(w,'hnbridge');w.bridge(True);app.processEvents()
                sub=w.childrenCG[-1];pj=sub.studio.project()
                assert pj['px']*pj['py']==12 and pj['nx']==252
                grab(sub,'hnproject');sub.close();w.go(0)
            v.tabs.setCurrentText('波形拟合');app.processEvents();v.pick.setCurrentIndex(1);v.spin.setValue(24)
            grab(w,'held'+str(ip))
            assert '五折留出预测' in v.hint.text()
            if 'siteParams' in r:
                assert v.pick.count()==4
                v.pick.setCurrentIndex(0);v.spin.setValue(4);grab(w,'site'+str(ip))
                v.pick.setCurrentIndex(3);v.spin.setValue(24);grab(w,'opposite'+str(ip))
                assert '另一水平分量' in v.hint.text() and v.spin.maximum()==40
    from hncase import SPECTRUM
    spec=locate_case(SPECTRUM)
    if (spec/'复算/input.mat').is_file():
        from hnspectrum import run
        target=d/'spectrum';target.mkdir(exist_ok=True)
        run(spec,target,1)
        from dataio import readmat
        import numpy as np
        for j in (1,2):
            a=readmat(target/f'plane{j}.mat');b=readmat(spec/f'plane{j}.mat')
            assert np.allclose(a['substf'],b['substf']) and np.allclose(a['holdout'],b['holdout'])
        w.showdata(a,'会宁 · 振幅复算');w.viewer.tabs.setCurrentText('波形拟合');grab(w,'spectrumfit')
    w.go(4);grab(w,'env');w.go(2);grab(w,'log');assert not errors,errors
    (d/'passed.txt').write_text('GUI OK',encoding='utf8')
    w.close()
