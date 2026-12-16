"""Disposable GUI: parent-induced shear must survive preview and native Apply."""
import os,sys,traceback
from pathlib import Path
import bpy

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.check_mirror_preview import run


def tick():
    try:
        window=bpy.context.window_manager.windows[0]
        area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=window,area=area,region=region):
            run(source_shear=True)
            run(reference_shear=True)
        print('AFFINE MODIFIER PREVIEW PASSED',flush=True)
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)


bpy.app.timers.register(tick,first_interval=1)
