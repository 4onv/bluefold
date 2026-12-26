"""The fixed plan: the next settings without any AI, one change at a time, starting from the best run so far.

It is a plain search over neighbouring settings. The numbers decide the order. It works without internet and without a
subscription, and with the same runs it always says the same.
"""

FACTOR = 3  # for the learning rate, up and down
CLEAR = 0.02  # a smaller change than this share of the practice loss is no change, as in the engine's judge.py
NEAR = 0.95  # after this share of the steps a run is at its end. Its last two checks can be one step apart, which says nothing


def tidy(number):
    return float(f"{number:.2g}")


def ideas(last, top, checks, follows):
    """(reason, run to start from, changed settings), the first one to try first. The end is (reason, None, None).

    `top` is the best finished run, `checks` its practice losses as [step, loss], and `follows` says whether the steps of
    the run to start from follow from its rows and epochs.
    """
    if not top:
        yield from repairs(last)
        return
    s, name = top["settings"], top["run"]
    found = (top["answers"] or {}).get("practice") or {}
    if found.get("rows") and found.get("matches") == found["rows"]:
        yield f"{name} already gets every practice question right, so these questions cannot show anything better.", None, None
        return
    longer = dict(epochs=tidy(2 * s["epochs"])) if follows else dict(maxSteps=2 * s["maxSteps"])
    # The learning rate goes down to zero, so the practice loss always flattens at the end, and that it no longer falls says nothing. Whether
    # it rose does: in six of seven runs that told whether twice as long was worth it. One of them went from 23 to 48 of 48 right.
    lowest = min(checks, key=lambda c: c[1]) if checks else None
    rose = bool(checks) and min(c[1] for c in checks if c[0] >= NEAR * checks[-1][0]) > lowest[1] * (1 + CLEAR)
    if rose and lowest[0]:
        yield f"The practice loss of {name} was lowest at step {lowest[0]} and rose after that. This run ends there.", top, dict(maxSteps=lowest[0])
    elif checks and not rose:
        yield f"The practice loss of {name} had not risen at its end, so more training may still help. This run trains twice as long.", top, longer
    rate, size, strength = s["learningRate"], s["loraR"], s["loraAlpha"]
    best = f"{name} did best so far, with a learning rate of {rate:g}."
    yield f"{best} This run uses three times that.", top, dict(learningRate=tidy(rate * FACTOR))
    yield f"{best} This run uses a third of that.", top, dict(learningRate=tidy(rate / FACTOR))
    yield f"{name} did best so far, with a trained part of size {size}. This run doubles it.", top, dict(loraR=2 * size, loraAlpha=2 * strength)
    if rose or not checks:
        yield f"{name} did best so far, after {s['maxSteps']} steps. This run trains twice as long.", top, longer
    if size > 1:
        yield f"{name} did best so far, with a trained part of size {size}. This run halves it.", top, dict(loraR=size // 2, loraAlpha=max(1, strength // 2))
    yield f"Every setting next to those of {name} has been tried, and {name} is still the best.", None, None


def repairs(last):
    """No run has finished yet, so first get one through."""
    s, name, why = last["settings"] or {}, last["run"], last["endedBy"]
    if why == "out_of_memory" and s["batch"] > 1:
        yield f"{name} ran out of memory. This run takes half as many rows per step.", last, dict(batch=s["batch"] // 2)
    elif why == "not_a_number":
        yield f"The loss of {name} stopped being a number. This run uses a quarter of its learning rate.", last, dict(learningRate=tidy(s["learningRate"] / 4))
    elif why == "time_limit" and s["maxSteps"] > 1:
        yield f"{name} reached its time limit. This run takes half as many steps.", last, dict(maxSteps=s["maxSteps"] // 2)
    yield f"{name} did not finish, and other settings will not change that: {last['reason']}", None, None
