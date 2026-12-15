"""The full rehearsal. Run with `-s` to see the scorecard:  uv run pytest tests/integration/test_rehearsal.py -s"""
import pytest

from tests.fakes.shift import make_specs, run_shift
from tests.integration.helpers import CHANGE, deliver, go_live, order_args

pytestmark = pytest.mark.integration


def test_the_script_has_about_forty_tickets_with_unique_ids():
    specs = make_specs()
    assert len(specs) == 40 and len({s.tid for s in specs}) == 40


async def test_the_whole_shift_scores_perfectly(env):
    card = await run_shift(env, CHANGE, order_args, go_live, deliver)
    print(card.render())
    assert card.deliveries == 40
    assert card.perfect(), card.render()
    assert card.served.get("1.0.0") and card.served.get("1.1.0")   # traffic really crossed the switch
    assert card.duplicates_ignored >= 1
