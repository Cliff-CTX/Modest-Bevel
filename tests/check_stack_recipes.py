"""Recipe shelf invariants without Blender or mesh copies."""
import importlib.util
import sys
from pathlib import Path
import unittest

source = Path(__file__).resolve().parents[1] / 'modest_bevel/bevel_stack_history.py'
spec = importlib.util.spec_from_file_location('stack_recipes', source)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)


class RecipeTests(unittest.TestCase):
    names = ('profile', 'wall_material', 'twist', 'join_bands')
    defaults = (0., -1, 0., '')

    def recipe(self, value):
        return module.Recipe.capture(((0., value, 4, False, (.1, 1, .2, ''), True),),
                                     self.names, ('Other', 'Walls'), 1.)

    def test_six_unique_recipes_and_recent_use(self):
        shelf = module.RecipeShelf()
        for i in range(8):
            shelf.remember(self.recipe(i+1))
        self.assertEqual([r.stages[0][1] for r in shelf.entries], [8, 7, 6, 5, 4, 3])
        shelf.remember(self.recipe(5))
        self.assertEqual([r.stages[0][1] for r in shelf.entries], [5, 8, 7, 6, 4, 3])
        shelf.remember(module.Recipe((), ()))
        self.assertEqual(len(shelf.entries), 6)

    def test_material_names_and_physical_units(self):
        recipe = self.recipe(2)
        states, missing = recipe.decode(self.names, ('Walls', 'Other'), .01)
        self.assertFalse(missing)
        self.assertEqual(states[0][1], 200.)
        self.assertEqual(states[0][4][0], 10.)
        self.assertEqual(states[0][4][1], 0)
        again = module.Recipe.capture(states, self.names, ('Walls', 'Other'), .01)
        self.assertEqual(recipe.key, again.key)
        states, missing = recipe.decode(self.names, (), 1.)
        self.assertTrue(missing)
        self.assertEqual(states[0][4][1], -1)

    def test_span_bookkeeping_is_not_reapplied(self):
        states = ((0., 1., 4, False, (.1, -1, .2, '4,4'), True),
                  (0., 0., 1, False, self.defaults, False))
        clean = module.canonical(states, self.names, self.defaults)
        self.assertEqual(len(clean), 1)
        self.assertEqual(clean[0][4], (.1, -1, .2, ''))


if __name__ == '__main__':
    unittest.main()
