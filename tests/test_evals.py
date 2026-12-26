"""Results of more evaluation tools. DeepEval 4.3.7 and EvalScope 1.16.0 wrote these files themselves. NeMo Gym's is built after its source."""

import json
import shutil
from pathlib import Path

from bluefold import api

FILES = Path(__file__).parent / "files"


def test_deepeval(place):
    found = api.read_results(FILES / "deepeval.json")
    assert found["tool"] == "DeepEval"
    passed = next(r for r in found["results"] if r["metric"] == "passed")
    assert (passed["questions"], round(passed["average"], 3), passed["kind"], passed["higherIsBetter"]) == (6, 0.667, "right_wrong", True)
    given = json.loads((FILES / "deepeval.json").read_text())
    for case in given["testCases"]:
        case["success"] = True
    (place / "better.json").write_text(json.dumps(given))
    c = api.compare(FILES / "deepeval.json", place / "better.json", project=".", metric="passed")
    assert (c["better"], c["worse"], c["same"], c["verdict"]) == (2, 0, 4, "uncertain")


def test_evalscope(place):
    file = place / "reviews/mock/general_qa_small.jsonl"
    shutil.copytree(FILES / "evalscope/reviews", place / "reviews")
    found = api.read_results(file)
    assert found["tool"] == "EvalScope" and {r["model"] for r in found["results"]} == {"mock"} and {r["questions"] for r in found["results"]} == {6}
    metric = found["results"][0]["metric"]
    c = api.compare(file, file, project=".", metric=metric)
    assert (c["better"], c["worse"], c["same"]) == (0, 0, 6)


def test_nemo_gym(place):
    def rollouts(name, rewards):
        rows = [dict(_ng_task_index=t, _ng_rollout_index=k, reward=r, mask_sample=r is None, responses_create_params=dict(input=[dict(role="user", content=f"Question {t}")]), response=dict(model=name)) for t, tries in enumerate(rewards) for k, r in enumerate(tries)]
        (place / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        return place / f"{name}.jsonl"

    old, new = rollouts("before", [[0, 0], [1, 0], [1, 1]]), rollouts("after", [[1, 1], [1, None], [1, 1]])
    found = api.read_results(new)
    assert found["tool"] == "NeMo Gym" and found["results"][0]["model"] == "after" and "1 try is marked as failed" in found["notes"][0]
    c = api.compare(old, new, project=".")
    assert c["better"] >= 1 and c["worse"] == 0
