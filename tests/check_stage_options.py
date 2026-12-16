"""Ordered options remain compatible with older stage histories."""
import importlib.util
from pathlib import Path
import unittest

source = Path(__file__).resolve().parents[1] / 'modest_bevel/bevel_options.py'
spec = importlib.util.spec_from_file_location('bevel_options', source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
StageOptions, Option = module.StageOptions, module.Option


class OptionsTests(unittest.TestCase):
    def test_existing_tuple_layout_and_named_access(self):
        value = StageOptions(profile=.25, bend_angle=.5, bend_direction=1.)
        self.assertEqual(value[6], value.profile)
        self.assertEqual(value[26], value.bend_angle)
        self.assertEqual(value[27], value.bend_direction)
        self.assertEqual(tuple(value)[Option.BEND_ANGLE], .5)
        self.assertEqual(StageOptions.read(tuple(value)), value)

    def test_old_histories_receive_only_missing_defaults(self):
        value = StageOptions(profile=.25, twist=.5, profile_bias=-.3)
        for size in (8, 19, 25, 26, 28):
            old = tuple(value)[:size]
            restored = StageOptions.read(old)
            self.assertEqual(restored[:size], old)
            self.assertEqual(restored[size:], StageOptions()[size:])
            self.assertEqual(len(restored), 28)


if __name__ == '__main__':
    unittest.main()
