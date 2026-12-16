"""Exercise the shared shaping-key interface without Blender or wall-clock waits."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest


source = Path(__file__).resolve().parents[1] / 'modest_bevel/bevel_adjustment.py'
spec = importlib.util.spec_from_file_location('bevel_adjustment', source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def event(key, value='PRESS', x=0, y=0, repeat=False):
    return SimpleNamespace(type=key, value=value, mouse_x=x, mouse_y=y, is_repeat=repeat)


class AdjustmentTests(unittest.TestCase):
    def setUp(self):
        self.gesture = module.AdjustmentGesture()

    def handle(self, item, time, **kwargs):
        return self.gesture.handle(item, time, .5, 3, adjustment_keys=('T', 'D'), **kwargs)

    def test_tap_then_same_key_confirmation(self):
        self.assertFalse(self.gesture.begin(event('T'), 0, .5))
        self.assertEqual(self.handle(event('T', 'RELEASE'), .1), 'LATCH')
        self.assertEqual(self.handle(event('MOUSEMOVE', x=20), .2), 'MOVE')
        self.assertEqual(self.handle(event('T'), .3), 'CONFIRM')
        self.assertIsNone(self.handle(event('T', 'RELEASE'), .4))

    def test_hold_release_and_reset_have_distinct_lifetimes(self):
        self.gesture.begin(event('T'), 0, .5)
        self.assertEqual(self.handle(event('MOUSEMOVE', x=20), .1), 'MOVE')
        self.assertEqual(self.handle(event('T', 'RELEASE', x=20), .2), 'RELEASE')
        self.assertFalse(self.gesture.begin(event('T'), .3, .5))
        self.assertEqual(self.handle(event('T', 'RELEASE'), .4), 'LATCH')
        self.assertEqual(self.handle(event('T'), .5), 'SWITCH')
        self.assertTrue(self.gesture.begin(event('T'), .5, .5))
        self.assertEqual(self.handle(event('T', 'RELEASE'), .6), 'RELEASE')

    def test_click_delayed_key_and_repeat(self):
        for confirm in ('LEFTMOUSE', 'T'):
            self.gesture.begin(event('T'), 1, .5)
            self.handle(event('T', 'RELEASE'), 1.1)
            self.assertEqual(self.handle(event('T', repeat=True), 1.2), 'WAIT')
            self.assertEqual(self.handle(event(confirm), 1.7), 'CONFIRM')

    def test_switch_cancel_and_remapped_key(self):
        self.gesture.begin(event('T'), 0, .5)
        self.handle(event('T', 'RELEASE'), .1)
        self.assertEqual(self.handle(event('D'), .2), 'SWITCH')
        self.assertFalse(self.gesture.begin(event('D'), .2, .5))
        self.assertIsNone(self.handle(event('ESC'), .3))
        self.gesture.cancel()
        self.assertFalse(self.gesture.begin(event('Z'), .4, .5))
        self.assertEqual(self.handle(event('Z', 'RELEASE'), .5), 'LATCH')
        self.gesture.cancel()
        self.assertFalse(self.gesture.begin(event('Z'), .6, .5))

    def test_threshold_rebase_and_snap_update(self):
        self.gesture.begin(event('D'), 0, .5)
        self.assertEqual(self.handle(event('MOUSEMOVE', x=2), .1), 'WAIT')
        self.assertEqual(self.handle(event('D', 'RELEASE', x=2), .2), 'LATCH')
        self.assertEqual(self.handle(event('MOUSEMOVE', x=4), .3), 'WAIT')
        self.assertEqual(self.handle(event('MOUSEMOVE', x=5), .4), 'MOVE')
        self.assertEqual(self.handle(event('LEFT_CTRL', x=5), .5, snap_event=True), 'MOVE')

    def test_all_stages_can_use_vertical_threshold(self):
        self.gesture.begin(event('T'), 0, .5)
        self.assertEqual(self.handle(event('MOUSEMOVE', y=4), .1, horizontal=False), 'MOVE')
        self.assertEqual(self.handle(event('T', 'RELEASE', y=4), .2), 'RELEASE')

    def test_rebase_preserves_movement_and_hold_lifetime(self):
        self.gesture.begin(event('V'),0,.5)
        self.handle(event('MOUSEMOVE',x=27),.1)
        self.gesture.rebase(event('LEFT_CTRL','RELEASE',x=27))
        self.assertEqual(self.handle(event('MOUSEMOVE',x=28),.2),'MOVE')
        self.assertEqual(self.gesture.started,0)
        self.assertEqual(self.handle(event('V','RELEASE',x=28),.3),'RELEASE')


if __name__ == '__main__':
    unittest.main()
