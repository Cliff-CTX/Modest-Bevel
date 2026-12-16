"""All six Mirror/Subdivision/Smooth by Angle orders, toggles and native parity."""
import runpy
from pathlib import Path
runpy.run_path(str(Path(__file__).with_name('check_mirror_preview.py')),
              init_globals={'COMBINED_STACKS': True},run_name='__main__')
