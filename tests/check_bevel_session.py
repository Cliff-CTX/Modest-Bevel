"""Exercise live session routing without Blender or a viewport."""
import importlib.util
from contextlib import contextmanager
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch


def load_session():
    package = '_bevel_session_test'
    modules = {package: ModuleType(package)}
    modules[package].__path__ = []
    for name in ('bevel_bindings', 'bevel_gestures', 'bevel_gizmo_groups',
                 'bevel_ui', 'bevel_numbers', 'bevel_readout', 'bevel_feedback', 'bevel_status'):
        modules[package + '.' + name] = ModuleType(package + '.' + name)
    for name, attributes in {'bevel_bindings': ('translate',), 'bevel_gestures': ('gizmo_hidden',),
                             'bevel_gizmo_groups': ('state',),
                             'bevel_ui': ('route_interface', 'update_capture', 'gesture_context')}.items():
        for attribute in attributes:
            setattr(modules[package + '.' + name], attribute, None)
    path = Path(__file__).resolve().parents[1] / 'modest_bevel/bevel_session.py'
    spec = importlib.util.spec_from_file_location(package + '.session', path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.module = m = load_session()
        self.calls = []
        self.event = SimpleNamespace(type='MOUSEMOVE')
        self.result = {'RUNNING_MODAL'}
        self.feedback_result = self.interface_result = self.gizmo_result = None
        self.alive = True
        self.hidden = False
        self.fail_handle = False
        def record(name):
            def call(*args):
                self.calls.append(name)
            return call
        def handle(*args):
            self.calls.append('handle')
            self.hidden = True
            if self.fail_handle:
                raise ValueError('bad gesture')
            return self.result
        @contextmanager
        def gesture(*args):
            self.calls.append('enter')
            try:
                yield
            finally:
                self.calls.append('exit')
        def translate(tool, event):
            self.calls.append('translate')
            return event
        def feedback(*args):
            self.calls.append('feedback_input')
            return self.feedback_result
        def route(*args):
            self.calls.append('route')
            return self.interface_result
        def gizmo(context, event):
            self.calls.append('gizmo')
            return event, self.gizmo_result
        m.translate = translate
        m.gizmo_hidden = lambda tool: self.hidden
        m.gizmo_state = lambda tool: None
        m.route_interface = route
        m.gesture_context = gesture
        m.update_capture = record('capture')
        m.bevel_feedback.input_event = feedback
        m.bevel_feedback.update = record('feedback_update')
        m.bevel_readout.update = record('readout')
        m.bevel_numbers.observe = record('numbers')
        m.bevel_status.update = record('status')
        m.bevel_status.clear = record('status_clear')
        self.tool = SimpleNamespace(gizmo_input=gizmo, handle=handle,
                                    update_gizmo_group=record('group'),
                                    session_alive=lambda: self.alive,
                                    region=SimpleNamespace(tag_redraw=record('redraw')),
                                    cleanup=record('cleanup'), report=record('report'))

    def run_event(self):
        return self.module.modal(self.tool, None, self.event)

    def test_intermediate_motion_skips_processing_without_losing_capture(self):
        self.event.type = 'INBETWEEN_MOUSEMOVE'
        for key in (None, 'V', 'LEFTMOUSE', 'RIGHTMOUSE'):
            self.tool.interface_drag_key = key
            self.assertEqual(self.run_event(), {'RUNNING_MODAL'} if key else {'PASS_THROUGH'})
            self.assertEqual(self.tool.interface_drag_key, key)
            self.assertEqual(self.calls, [])
        self.event.type = 'MOUSEMOVE'
        self.run_event()
        self.assertIn('handle', self.calls)
        self.assertIn('readout', self.calls)

    def test_running_order_and_redraw_after_state_change(self):
        self.assertEqual(self.run_event(), {'RUNNING_MODAL'})
        self.assertEqual(self.calls, ['translate', 'feedback_input', 'route', 'enter',
            'gizmo', 'handle', 'group', 'capture', 'redraw', 'numbers', 'readout',
            'feedback_update', 'status', 'exit'])

    def test_feedback_consumption_updates_status_unless_terminal(self):
        for result in ({'RUNNING_MODAL'}, {'FINISHED'}, {'CANCELLED'}):
            with self.subTest(result=result):
                self.calls.clear()
                self.feedback_result = result
                self.assertEqual(self.run_event(), result)
                self.assertEqual(self.calls, ['translate', 'feedback_input'] +
                                 ([] if result & {'FINISHED', 'CANCELLED'} else ['status']))

    def test_interface_consumption_stops_before_gesture_context(self):
        self.interface_result = {'PASS_THROUGH'}
        self.assertEqual(self.run_event(), self.interface_result)
        self.assertEqual(self.calls, ['translate', 'feedback_input', 'route'])

    def test_gizmo_consumption_skips_native_handling(self):
        self.gizmo_result = {'RUNNING_MODAL'}
        self.run_event()
        self.assertNotIn('handle', self.calls)
        self.assertIn('capture', self.calls)

    def test_pass_through_clears_status_after_feedback(self):
        self.result = {'PASS_THROUGH'}
        self.assertEqual(self.run_event(), self.result)
        self.assertEqual(self.calls[-3:], ['feedback_update', 'status_clear', 'exit'])

    def test_terminal_result_does_not_update_group(self):
        self.result = {'FINISHED'}
        self.alive = False
        self.run_event()
        self.assertEqual(self.calls[-3:], ['handle', 'capture', 'exit'])

    def test_timer_and_dead_session_skip_presentation_updates(self):
        for alive, event_type in ((True, 'TIMER'), (False, 'MOUSEMOVE')):
            with self.subTest(alive=alive, event_type=event_type):
                self.calls.clear()
                self.alive = alive
                self.event.type = event_type
                self.run_event()
                self.assertEqual(self.calls[-3:], ['group', 'capture', 'exit'])

    def test_error_unwinds_gesture_before_cleanup_and_report(self):
        self.fail_handle = True
        self.assertEqual(self.run_event(), {'CANCELLED'})
        self.assertEqual(self.calls[-4:], ['handle', 'exit', 'cleanup', 'report'])


if __name__ == '__main__':
    unittest.main()
