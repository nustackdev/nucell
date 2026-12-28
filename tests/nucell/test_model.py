"""Long random runs of changes, on a real system and on the plain one of ``model``.

After every step the whole store is compared, and so is each refusal. A failure
prints its seed and the shortest run that still fails. For a longer run::

    NUCELL_MODEL_RUNS=50 pytest tests/nucell/test_model.py
"""

from __future__ import annotations

import os
from random import Random

import pytest
from model import STORES, Change, outcomes, play, random_steps, shortest

from nucell.errors import Exists, Missing, Refused


#: How many seeds each store gets, in sync and in async.
RUNS = int(os.environ.get("NUCELL_MODEL_RUNS", "1"))
STEPS = 400
WAYS = [(store, how) for store in STORES for how in ("sync", "async")]


def steps_of(seed):
    return random_steps(Random(seed), STEPS)  # noqa: S311


@pytest.mark.parametrize(("store", "how"), WAYS)
@pytest.mark.parametrize("run", range(RUNS))
async def test_a_system_does_what_the_spec_says(open_store, store, how, run):
    seed = f"{store}-{how}-{run}"

    async def played(steps):
        with open_store(store, sync=how == "sync") as system:
            await play(steps, system)

    async def fails(steps):
        try:
            await played(steps)
        except Exception:
            return True
        return False

    steps = steps_of(seed)
    try:
        await played(steps)
    except Exception as error:
        needed = "\n".join(map(repr, await shortest(steps, fails)))
        pytest.fail(f"seed {seed}: {error}\nthis is enough to fail:\n{needed}")


def test_the_runs_reach_every_change_and_every_refusal():
    seeds = [f"{store}-{how}-0" for store, how in WAYS]
    seen = set().union(*(outcomes(steps_of(seed)) for seed in seeds))
    reasons = {
        "make": (Refused,),
        "add": (Missing, Exists, Refused),
        "append": (Missing, Exists, Refused),
        "prepend": (Missing, Exists, Refused),
        "before": (Missing, Exists, Refused),
        "after": (Missing, Exists, Refused),
        "replace_with": (Missing, Exists, Refused),
        "replace_children": (Missing, Exists, Refused),
        "wrap_all": (Missing, Exists, Refused),
        "unwrap": (Missing, Exists, Refused),
        "set_name": (Missing, Exists, Refused),
        "attach": (Missing, Exists, Refused),
        "edit": (Missing, Exists, Refused),
        "clone": (Missing, Refused),
        "detach": (Missing, Refused),
        "set_attribute": (Missing, Refused),
        "remove_attribute": (Missing, Refused),
        "set_attributes": (Missing, Refused),
        "add_class": (Missing, Refused),
        "remove_class": (Missing, Refused),
        "toggle_class": (Missing, Refused),
        "set_class": (Missing, Refused),
        "set_content": (Missing, Refused),
        "del_attribute": (Missing, Refused),
    }
    expected = {(op, reason) for op, refused in reasons.items() for reason in (None, *refused)}
    assert seen - {("init_store", None)} == expected


async def test_a_failing_run_is_cut_down_to_what_it_needs():
    steps = steps_of("any")
    first, last = Change("make", {"new": "x"}), Change("detach", {"many": ["x"]})
    steps.insert(20, [first])
    steps.insert(50, [steps[0][0], last])

    async def fails(steps):
        flat = [change for step in steps for change in step]
        return first in flat and last in flat[flat.index(first) :]

    assert await shortest(steps, fails) == [[first], [last]]
