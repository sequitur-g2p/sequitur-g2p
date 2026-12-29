import types

import numpy as np
import pytest

from sequitur_g2p.sequitur import FixedDiscounts, StaticDiscounts


@pytest.mark.parametrize(
    "makeAdjuster",
    [lambda d: StaticDiscounts(None, None, d, False), FixedDiscounts],
    ids=["static", "fixed"],
)
def test_discount_is_extended_to_higher_order(makeAdjuster):
    adjuster = makeAdjuster([0.1, 0.2])
    context = types.SimpleNamespace(log=None)
    # as in training, the previous model still refers to its discounts
    previous = adjuster.adjust(context, None, 1)
    extended = adjuster.adjust(context, None, 3)
    np.testing.assert_array_equal(extended, [0.1, 0.2, 0.2, 0.2])
    np.testing.assert_array_equal(previous, [0.1, 0.2])
