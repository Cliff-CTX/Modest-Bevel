"""Adjustment activity observed through the same seam as presentation/capture."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
s=importlib.util.spec_from_file_location('activity',Path(__file__).resolve().parents[1]/'modest_bevel/bevel_activity.py')
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)

class Tool(m.AdjustmentOwner):
    def __init__(self):
        self.key_actions={'T':'twist'}
        self.chain_gesture=self.held_adjustment=self.segment_drag=self.drag=None
        self.adjustment=NS(key=None,latched=False,moved=False)
        self.chain_adjustment=NS(key=None,latched=False)
        self.segment_moved=False
        self.axis=None;self.stroke_axis=None;self.handle_drag=None
    def adjusted_property(self,key):return self.key_actions[key]
    def in_cage(self):return False

class ActivityTests(unittest.TestCase):
    def test_idle(self):self.assertIsNone(Tool().adjustment_activity())
    def test_held_then_latched_then_moved(self):
        t=Tool();t.held_adjustment=('T',0,1)
        self.assertEqual(t.adjustment_activity().capture_key,'T')
        self.assertIsNone(t.adjustment_activity().readout_property)
        t.adjustment.key='T';t.adjustment.latched=True;t.adjustment.moved=True
        a=t.adjustment_activity()
        self.assertIsNone(a.capture_key);self.assertEqual(a.readout_property,'twist')
    def test_chain_owns_priority_and_property(self):
        t=Tool();t.held_adjustment=('T',0,1)
        t.chain_gesture=dict(key='T',prop='span_twist',moved=True)
        a=t.adjustment_activity()
        self.assertEqual((a.action,a.prop,a.capture_key),('twist','span_twist','T'))
    def test_segment_and_native_amount_adapters(self):
        t=Tool();t.segment_drag=(0,0,1);t.segment_moved=True
        self.assertEqual(t.adjustment_activity().readout_property,'segments')
        t.segment_drag=None;t.drag=dict(key='LEFTMOUSE',axis=('amount',None),moved=True)
        a=t.adjustment_activity();self.assertEqual((a.action,a.readout_property),('inset','amount'))
    def test_direction_detection_then_handle(self):
        t=Tool();t.drag=(0,0)
        self.assertIsNone(t.adjustment_activity().prop)
        t.handle_drag=('shift',None)
        self.assertEqual(t.adjustment_activity().readout_property,'shift')

    def test_selected_readout_uses_delta_including_zero_and_negative(self):
        t=Tool();t.twist=4.
        for delta in (0.,-.25,.5):
            t.chain_gesture=dict(selection=(0,0),delta=delta)
            display=t.readout_value('twist')
            self.assertEqual(display.value,delta)
            self.assertTrue(display.is_change)
        t.chain_gesture=dict(selection=None,delta=9.)
        self.assertEqual(t.readout_value('twist'),m.ReadoutValue(4.))

    def test_readout_counts_are_owned_and_only_apply_to_segments(self):
        t=Tool();t.segments=4;t.twist=.2
        t.drag_counts=[2,4];t.last_drag_counts=[3,5]
        self.assertEqual(t.readout_value('segments').counts,(3,5))
        self.assertEqual(t.readout_value('twist').counts,())
        t.drag_counts=None
        self.assertEqual(t.readout_value('segments').counts,())

if __name__=='__main__':unittest.main()
