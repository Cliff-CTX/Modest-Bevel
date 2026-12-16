"""Physical bindings can change without altering modal actions or saved overrides."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

source=Path(__file__).resolve().parents[1]/'modest_bevel/bevel_bindings.py'
spec=importlib.util.spec_from_file_location('bevel_bindings',source)
bindings=importlib.util.module_from_spec(spec);spec.loader.exec_module(bindings)


class BindingTests(unittest.TestCase):
    def test_adjacent_bend_defaults_and_center_bias(self):
        prefs=SimpleNamespace(bevel_bindings='',bevel_key_layout='DTFSCV_')
        keys=bindings.bindings(prefs)
        self.assertEqual((keys['bend_angle'],keys['bend_direction'],keys['mirrored_bias']),('V','C','Z'))
        self.assertEqual(len(keys),len(set(keys.values())))

    def test_explicit_and_legacy_customizations_survive(self):
        prefs=SimpleNamespace(bevel_bindings='{"bend_direction":"J","mirrored_bias":"K"}',bevel_key_layout='DTFSGV_')
        keys=bindings.bindings(prefs)
        self.assertEqual((keys['bend_direction'],keys['mirrored_bias']),('J','K'))
        prefs.bevel_bindings=''
        self.assertEqual(bindings.bindings(prefs)['mirrored_bias'],'G')

    def test_press_release_and_double_click_reach_the_same_actions(self):
        keys=bindings.bindings(SimpleNamespace())
        tool=SimpleNamespace(physical_actions=keys,numeric_entry=None,numeric_ignored_releases=set())
        for action,key in (('bend_direction','C'),('mirrored_bias','Z')):
            for value in ('PRESS','RELEASE','DOUBLE_CLICK'):
                original=SimpleNamespace(type=key,value=value,ctrl=False)
                translated=bindings.translate(tool,original)
                self.assertEqual(translated.type,bindings.CANONICAL[action])
                self.assertEqual(translated.value,value)
        undo=SimpleNamespace(type='Z',value='PRESS',ctrl=True,alt=False)
        self.assertIs(bindings.translate(tool,undo),undo)

    def test_only_physical_undo_shortcut_changes_history(self):
        # C's internal code is Z. Holding Ctrl to snap or releasing C while
        # Ctrl is held must not turn a Bend adjustment into Undo/Redo.
        for prefs in (SimpleNamespace(), SimpleNamespace(bevel_bindings='{"bend_direction":"J"}')):
            tool=SimpleNamespace(physical_actions=bindings.bindings(prefs),numeric_entry=None,numeric_ignored_releases=set())
            for shift in (False,True):
                for key in (tool.physical_actions['bend_direction'],'Z'):
                    for value in ('PRESS','RELEASE'):
                        original=SimpleNamespace(type=key,value=value,ctrl=True,shift=shift,alt=False)
                        event=bindings.translate(tool,original)
                        self.assertEqual(bindings.undo_requested(event),key=='Z' and value=='PRESS')
                        if key=='Z' and value=='RELEASE':
                            self.assertEqual(event.type,bindings.CANONICAL['mirrored_bias'])
                alt_undo=SimpleNamespace(type='Z',value='PRESS',ctrl=True,shift=shift,alt=True)
                self.assertFalse(bindings.undo_requested(bindings.translate(tool,alt_undo)))


if __name__=='__main__':unittest.main()
