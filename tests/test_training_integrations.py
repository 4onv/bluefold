"""Local training integrations use explicit selections and keep examples and secrets out of summaries."""

import json
import sqlite3
import struct
import sys
from urllib.parse import parse_qs, urlsplit

import pytest

from bluefold import api, training_tracker
from bluefold.engine import Problem


def private(value):
    assert "PRIVATE" not in json.dumps(value)


def test_parquet(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    path = tmp_path / "PRIVATE.parquet"
    values = dict(step=[2, 2, 3, 3, 4, 4, 4], prompt=[[dict(role="user", content="PRIVATE")]] * 7,
                  completion=["a", "b", "c", "d", "e", "f", "g"], advantage=[5] * 7,
                  accuracy=[1, 0, 0, 0, 0, 0, 1], style=[0, 1, 0, 1, 1, 2, 2], metadata=["PRIVATE"] * 7)
    pq.write_table(pa.table(values), path, row_group_size=2)
    assert api.training_reward_columns(path) == ["accuracy", "style"]
    report = api.training_rollouts(path, reward="accuracy", compare_reward="style")
    private(report)
    assert report["format"] == "trl" and report["flat"] == 1
    assert [(g["disagree"], g["tied"]) for g in report["items"]] == [(True, False), (False, True), (False, True)]
    group = dict(group=1, stamp=report["stamp"])
    opened = api.training_rollouts(path, reward="accuracy", compare_reward="style", **group)
    assert "PRIVATE" in opened["prompt"] and opened["answers"][0] == dict(text="a", score=1, other=0)
    for options in [dict(reward="advantage"), dict(reward="style", compare_reward="style"),
                    dict(reward="style", compare_reward="accuracy", **group)]:
        with pytest.raises(Problem):
            api.training_rollouts(path, **options)
    pq.write_table(pa.table(dict(values, style=[None, 1, 0, 1, 1, 2, 2])), path)
    partial = api.training_rollouts(path, reward="accuracy", compare_reward="style")
    assert partial["rows"] == 6 and partial["coverage"] == dict(total=7, skipped=1, scoredA=7, scoredB=6)
    with pytest.raises(Problem, match="changed"):
        api.training_rollouts(path, reward="accuracy", compare_reward="style", **group)


def test_missing_rewards_use_complete_rows_and_stamp_skipped_text(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    path = tmp_path / "rollouts.parquet"
    nan = float("nan")
    values = dict(step=[1, 2, 2, 2, 2], prompt=["PRIVATE"] * 5,
                  completion=["skipped", "skipped", "skipped", "zero", "one"],
                  a=[None, nan, 100, 0, 1], b=[nan, 100, None, 1, 0])
    pq.write_table(pa.table(values), path)
    single = api.training_rollouts(path, reward="a")
    assert single["coverage"] == dict(total=5, skipped=2, scoredA=3, scoredB=None)
    assert single["items"][0]["max"] == 100
    options = dict(reward="a", compare_reward="b")
    result = api.training_rollouts(path, **options)
    private(result)
    assert result["coverage"] == dict(total=5, skipped=3, scoredA=3, scoredB=3)
    assert result["rows"] == 2 and result["groups"] == 1
    item, = result["items"]
    assert item["step"] == 2 and item["max"] == 1 and item["min"] == 0 and item["disagree"] and not item["tied"]
    detail = dict(options, group=1, stamp=result["stamp"])
    assert [a["text"] for a in api.training_rollouts(path, **detail)["answers"]] == ["zero", "one"]
    values["completion"][0] = "changed excluded answer"
    pq.write_table(pa.table(values), path)
    with pytest.raises(Problem, match="changed"):
        api.training_rollouts(path, **detail)


@pytest.mark.parametrize(("a", "b", "error"), [
    ([None, float("nan")], [0, 1], "No answer"),
    ([None, 1], [1, None], "No answer"),
    ([None, 1], [float("inf"), 1], "finite numeric"),
    ([float("-inf"), 1], [None, 1], "finite numeric"),
])
def test_parquet_no_overlap_or_infinite(tmp_path, a, b, error):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    path = tmp_path / "bad.parquet"
    pq.write_table(pa.table(dict(step=[1, 1], prompt=["a", "a"], completion=["x", "y"], a=a, b=b)), path)
    with pytest.raises(Problem, match=error):
        api.training_rollouts(path, reward="a", compare_reward="b")


def test_normalized_jsonl_does_not_skip_missing_rewards(tmp_path):
    path = tmp_path / "rollouts.jsonl"
    for missing in [None, float("nan")]:
        path.write_text("\n".join(json.dumps(dict(prompt="a", completion="b", reward=r, step=1)) for r in [0, missing]))
        with pytest.raises(Problem, match="finite numeric"):
            api.training_rollouts(path)


def test_optional_arrow_unavailable(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    with pytest.raises(Problem, match="PyArrow"):
        api.training_reward_columns("PRIVATE.parquet")


def test_named_components_stay_local(tmp_path):
    path = tmp_path / "metrics.jsonl"
    name = "train/rewards/accuracy/mean"
    path.write_text(json.dumps({"step": 1, name: -0.1, "loss": 1, "rewards/PRIVATE/std": 1}))
    before = api.training_log(str(path))["workflow"]
    after = api.training_log(str(path), tags=[name])["workflow"]
    assert after["metricSeries"][-1]["source"] == name
    assert after["metricSeries"][:-1] == before["metricSeries"]
    assert after["review"] == before["review"] and after["analysis"] == before["analysis"]
    private(after)


def test_wandb_history_and_chart_runs(tmp_path):
    path = tmp_path / "PRIVATE.csv"
    path.write_text("Step,one - loss,one - loss__MAX,two - loss,PRIVATE\n1.0,1,7,2,3\n2,0.4,6,0.9,8\n")
    report = api.training_tracker(path)
    private(report)
    assert report["metrics"][0]["points"] == [[1, 1], [2, 0.4]]
    other = api.training_tracker(path, run=report["runs"][1]["id"])
    assert other["metrics"][0]["points"] == [[1, 2], [2, 0.9]]
    with pytest.raises(Problem):
        api.training_tracker(path, run="invalid")
    path = path.with_suffix(".jsonl")
    path.write_text(json.dumps({"train/global_step": 3, "_step": 900, "eval_loss": 0.1, "test_loss": 7, "prompt": "PRIVATE",
                                "train/rewards/math/mean": -1, "rewards/math/std": -3, "eval/rewards/math/std": 0.8}))
    result = api.training_tracker(path)
    private(result)
    assert result["axis"] == "train/global_step"
    assert [m["identity"] for m in result["metrics"]] == ["validate/loss", "train/rewards/math/mean", "validate/rewards/math/std"]
    with path.open("a") as f:
        f.write('\n{"_step":901,"loss":8}')
    with pytest.raises(Problem, match="consistent"):
        api.training_tracker(path)


def test_mlflow_sqlite_reads_only_selected_active_run(tmp_path):
    path = tmp_path / "PRIVATE.sqlite"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE runs(run_uuid TEXT, name TEXT, lifecycle_stage TEXT);
        INSERT INTO runs VALUES('a','first','active'),('b','second','active'),('c','PRIVATE','deleted');
        CREATE TABLE metrics(run_uuid TEXT, key TEXT, step INTEGER, timestamp INTEGER, value REAL, is_nan INTEGER);
        INSERT INTO metrics VALUES('a','loss',1,1,0.1,0),('b','loss',1,2,0.2,0),('b','loss',1,1,9,0),
                                  ('b','loss',2,2,8,1),('b','PRIVATE',1,1,8,0);
        CREATE TABLE logged_model_metrics(run_id TEXT, model_id TEXT, metric_name TEXT, metric_step INTEGER,
          metric_timestamp_ms INTEGER, metric_value REAL, dataset_name TEXT, dataset_digest TEXT);
        INSERT INTO logged_model_metrics VALUES('b','PRIVATE_MODEL','eval_loss',1,1,0.7,'PRIVATE','abcd'),
          ('b','PRIVATE_MODEL','eval_accuracy',2,2,0.8,'PRIVATE','efgh'),('b','PRIVATE_MODEL','test_loss',3,3,1,'PRIVATE',NULL);
    """)
    db.close()
    before = path.read_bytes()
    contents = set(tmp_path.iterdir())
    result = api.training_tracker(path, run="b")
    private(result)
    assert [r["id"] for r in result["runs"]] == ["a", "b"]
    assert result["metrics"][0]["points"] == [[1, .2]]
    first, second = result["checkpoints"]
    assert first["model"] == second["model"] and first["dataset"] != second["dataset"]
    assert first["phase"] == "validate" and first["value"] == 0.7
    assert second["label"] == "Accuracy" and second["unit"] == "ratio" and second["value"] == 0.8
    assert set(tmp_path.iterdir()) == contents and path.read_bytes() == before
    with pytest.raises(Problem):
        api.training_tracker(path, run="c")


def test_mlflow_localhost_paginates_with_no_credentials(monkeypatch):
    calls = []
    replies = [
        {"run": {"info": {"run_id": "abc"}, "data": {"metrics": [{"key": "train/loss"}, {"key": "PRIVATE"}]}}},
        {"metrics": [{"key": "train/loss", "value": 0.8, "step": "2", "model_id": "PRIVATE"}], "next_page_token": "more"},
        {"metrics": [{"key": "train/loss", "value": 1.2, "step": 1}]},
    ]

    class Server:
        status = 200

        def __init__(self, host, port, timeout):
            assert host == "127.0.0.1" and port == 5000 and 0 < timeout <= 2

        def request(self, method, url):
            assert method == "GET" and "PRIVATE" not in url
            calls.append(urlsplit(url))

        def getresponse(self):
            return self

        def read(self, limit):
            assert limit <= 16 * 2**20 + 1
            return json.dumps(replies.pop(0)).encode()

        def close(self):
            pass

    monkeypatch.setattr(training_tracker, "HTTPConnection", Server)
    for run in ["http://PRIVATE", "", False, "../"]:
        with pytest.raises(Problem):
            api.training_tracker(local_run=run)
    assert not calls
    result = api.training_tracker(local_run="abc")
    private(result)
    assert result["metrics"][0]["points"] == [[1, 1.2], [2, 0.8]]
    assert parse_qs(calls[-1].query) == dict(run_id=["abc"], metric_key=["train/loss"], page_token=["more"], max_results=["1000"])
    Server.status = 302
    with pytest.raises(Problem, match="redirects"):
        api.training_tracker(local_run="abc")
    assert len(calls) == 4


def test_adapter_metadata_only(tmp_path):
    config = tmp_path / "adapter_config.json"
    file = tmp_path / "adapter_model.safetensors"
    config.write_text(json.dumps(dict(peft_type="LORA", r=3, base_model_name_or_path="PRIVATE", revision="a" * 40)))
    tensors = {"PRIVATE.lora_A.weight": dict(dtype="F16", shape=[2, 4], data_offsets=[0, 16]),
               "PRIVATE.lora_B.weight": dict(dtype="F16", shape=[3, 2], data_offsets=[16, 28])}

    def write():
        header = json.dumps(tensors).encode()
        file.write_bytes(struct.pack("<Q", len(header)) + header + bytes(28))

    write()
    report = api.training_adapter(tmp_path)
    private(report)
    assert report["pairs"] == report["mismatched"] == 1 and report["parameters"] == 14
    assert report["pinned"] and report["base"]
    tensors["SECOND.lora_B.weight"] = tensors.pop("PRIVATE.lora_B.weight")
    write()
    assert api.training_adapter(tmp_path)["missing"] == 2
    tensors["SECOND.lora_B.weight"]["data_offsets"] = [15, 27]
    write()
    with pytest.raises(Problem, match="overlap"):
        api.training_adapter(tmp_path)
    file.unlink()
    (tmp_path / "adapter_model.bin").write_bytes(b"PRIVATE")
    with pytest.raises(Problem):
        api.training_adapter(tmp_path)
