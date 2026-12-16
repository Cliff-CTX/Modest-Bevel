"""Run the full preview/apply, normals, Undo and cleanup regression with the native asset."""
import runpy
from pathlib import Path
runpy.run_path(str(Path(__file__).with_name('check_subdivision_preview.py')),
              init_globals={'WITH_SMOOTH_MODIFIER': True})
