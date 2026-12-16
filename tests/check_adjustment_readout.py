"""Readout formatting consumes owned display values, never gesture storage."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from modest_bevel.bevel_activity import ReadoutValue
from modest_bevel.bevel_readout import label

class DisplayOnly:
    numeric_entry=None
    def __init__(self,value,subtype='NONE',name='Profile'):
        self.display=value
        self.properties=NS(bl_rna=NS(properties={'profile':NS(name=name,subtype=subtype)}))
    def readout_value(self,prop):return self.display
    def __getattr__(self,name):
        raise AssertionError('Readout inspected tool storage: '+name)

context=NS(scene=NS(unit_settings=NS(system='NONE',system_rotation='DEGREES')))
for value,expected in ((ReadoutValue(-.25,True),'Profile change  -0.25'),
                       (ReadoutValue(0.,True),'Profile change  0'),
                       (ReadoutValue(.5),'Profile  0.5'),
                       (ReadoutValue(4.,True,(2,6)),'Profile change  2–6'),
                       (ReadoutValue(4.,False,(3,3)),'Profile  3')):
    assert label(DisplayOnly(value),context,'profile')==expected
assert label(DisplayOnly(ReadoutValue(0.,True),'ANGLE','Twist'),context,'profile')=='Twist change  0.0°'
print('OWNED READOUT FORMATTING PASSED',flush=True)
