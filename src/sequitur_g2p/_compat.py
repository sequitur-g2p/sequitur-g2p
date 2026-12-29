"""
Support for the historic top-level modules ("import sequitur" etc.), which
were installed before the code moved into the sequitur_g2p package.
"""

import importlib
import sys
import warnings


def redirect(name):
    """
    Called by the top-level module `name` while it is being imported: puts the
    real module in its place, so that both names refer to the same objects.
    """
    target = __package__ + "." + name
    warnings.warn(
        "module '%s' is deprecated, use '%s' instead" % (name, target),
        DeprecationWarning,
        stacklevel=3,
    )
    sys.modules[name] = importlib.import_module(target)
