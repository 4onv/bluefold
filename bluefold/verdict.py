"""The last check of one run: the test questions, once, before and after training.

The rule was fixed before anybody saw a result: at least 30 questions, and the exact one-sided sign test at 5%.
A run that cannot be told apart from luck is `uncertain`, not better.
"""

from . import api, computers
from .engine import Problem, tasks
from .engine.evidence import ENOUGH, LUCK, needed, paired
from .engine.files import now, read_json, write_json
from .engine.project import Project

tasks.WORK["verdict"] = __name__


def start(project, run):
    p = Project(project)
    row = api.run(project, run)
    if row["state"] != "finished":
        raise Problem(f"{run} has not finished training (it is {row['state']})", "not_ready")
    if run in listing(project):
        raise Problem(f"{run} was already checked, and its result is kept", "test_questions")
    if not p.has_test(run):
        raise Problem(f"{run} has no test questions yet. Give it some first", "not_ready")
    taken = {p.used().get(r.key) for r in p.test(run)} - {None, run}
    if taken:
        raise Problem(f"These test questions were already used by {', '.join(sorted(taken))}. They work once. Bring new ones to check another run", "test_questions")
    return tasks.begin("verdict", dict(project=str(p.root.resolve()), run=run), dict(root=str(p.root), run=run), id=f"verdict-{p.root.name[:40]}-{run}", total=2 * len(p.test(run)), unit="questions")


def answered(task, going, before=0):
    """Follow the answers of one side. Whatever ends the check ends them as well."""
    try:
        while going["state"] not in tasks.ENDED:
            task.check()
            task.tell(going["reason"], done=before + (going["done"] or 0))
            going = tasks.wait_for(going["id"], 0.5)
    except BaseException:
        tasks.cancel(going["id"])
        raise
    if going["state"] != "done":
        raise Problem(going["reason"], going["code"], detail=going["detail"])


def work(task, root, run):
    p = Project(root)
    if "practice" not in (api.run(root, run)["answers"] or {}):
        answered(task, api.answer(root, run, "practice"))
    if run not in p.used().values():
        api.release(root, run)
    if computers.where(p, run):
        answered(task, computers.answer_test(p, run))  # both sides, where the run was trained
    else:
        answered(task, api.answer(root, run, "test", base=True))
        answered(task, api.answer(root, run, "test"), len(p.test(run)))
    return conclude(p, run)


def conclude(p, run):
    old, new = (api.answers(str(p.root), run, "test", base) for base in (True, False))
    pairs = [(a["matches"], b["matches"]) for a, b in zip(old, new, strict=True)]
    n, better, worse = len(pairs), sum(b and not a for a, b in pairs), sum(a and not b for a, b in pairs)
    found = paired(n, better, worse)
    count = f"The trained model got {better} more question{'s' * (better != 1)} right and {worse} more wrong, of {n}"
    plan = None
    if n < ENOUGH:
        verdict, text = "uncertain", f"Only {n} test questions, and at least {ENOUGH} are needed"
        plan = needed(n, better, worse)
    elif found["p"] <= LUCK:
        verdict, text = "better", f"{count}. " + luck(found["p"])
    elif found["reverse"] <= LUCK:
        verdict, text = "worse", f"{count}. " + luck(found["reverse"])
    elif better + worse == 0:
        verdict, text = "uncertain", f"Training changed no answer from wrong to right or back, on {n} questions"
    else:
        plan = needed(n, better, worse)
        verdict, text = "uncertain", f"{count}. That can be luck: two equally good models do this in {found['p'] if better >= worse else found['reverse']:.1%} of cases"
    if plan and verdict == "uncertain":
        text += f". About {plan:,} new questions would settle it, if the true difference is half of what was seen here"
    others = sum(1 for r in api.runs(str(p.root)) if r["set"] == p.set_name(p.made(run)["set"]))
    asked = (api.run(str(p.root), run)["answers"]["test"]["atOnce"] or {}).get("text")  # null when both sides were asked in the same groups
    result = dict(
        run=run, verdict=verdict, sentence=text + ".", questions=n, better=better, worse=worse, rightBefore=sum(a for a, _ in pairs), rightAfter=sum(b for _, b in pairs),
        chance=found["p"] if better >= worse else found["reverse"], atLeast=found["lower"] if verdict == "better" else None, atMost=found["upper"] if verdict == "worse" else None,
        runsWithThisData=others, note=" ".join(filter(None, ("An answer counts as right when it is the same text as the right answer.", asked))), checkedAt=now(),
    )  # fmt: skip
    write_json(p.root / "verdicts" / f"{run}.json", result)
    with p.lock():
        p.add("verdict", run, **{k: result[k] for k in ("verdict", "questions", "better", "worse", "chance")})
    return result


def luck(chance):
    return f"With two equally good models, luck alone does this in {chance:.1%} of cases" if chance >= 0.001 else "With two equally good models, luck alone does this in fewer than 1 of 1,000 cases"


def listing(project):
    p = Project(project)
    return {f.stem: read_json(f) for f in sorted((p.root / "verdicts").glob("run-*.json"))}
