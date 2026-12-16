"""Opt into advanced controls explicitly when a regression exercises them."""


def enable_features(prefs):
    from modest_bevel.bevel_gestures import FEATURE_ACTIONS
    for name in (*FEATURE_ACTIONS, 'support', 'stack_history'):
        setattr(prefs, 'bevel_enable_' + name, True)
    prefs.automatic_update_checks = False
