"""Training over a real SSH connection, with this computer as the other one: an sshd of its own on 127.0.0.1, new keys, and new home folders on both sides.

    python checks/ssh.py [TOOL]     TRL, or llamafactory, ms-swift

The other side has nothing yet, so it downloads the tool and the small model. In the middle of the training the connection
is cut for a while. LlamaFactory and ms-swift then train with pairs as well (DPO). The model is never on this side. Nothing
outside of the temporary folder is changed.
"""

import getpass
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import quiet  # noqa: E402

place = Path(tempfile.mkdtemp(prefix="bluefold-ssh-"))
there = place / "there"
os.environ.update(BLUEFOLD_HOME=str(place / "here"), BLUEFOLD_LOOK="1", PATH=f"{place / 'bin'}:{os.environ['PATH']}")

from bluefold import api  # noqa: E402
from bluefold.engine import tools  # noqa: E402


def prepare():
    """Keys, settings and folders. Returns the command that starts the server."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    for folder in (there / ".local/bin", place / "bin", place / "project"):
        folder.mkdir(parents=True)
    for key in ("host", "me"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", key, "-f", str(place / key)], check=True)
    shutil.copy(place / "me.pub", place / "authorized")
    (place / "known").write_text(f"[127.0.0.1]:{port} {(place / 'host.pub').read_text()}")
    (there / ".local/bin/uv").symlink_to(tools.uv())
    env = {"HOME": there, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", **({"UV_CACHE_DIR": os.environ["UV_CACHE_DIR"]} if "UV_CACHE_DIR" in os.environ else {})}
    (place / "sshd").write_text(
        f"Port {port}\nListenAddress 127.0.0.1\nHostKey {place / 'host'}\nPidFile {place / 'pid'}\nAuthorizedKeysFile {place / 'authorized'}\n"
        "PasswordAuthentication no\nKbdInteractiveAuthentication no\nUsePAM no\nStrictModes no\nSetEnv " + " ".join(f"{k}={v}" for k, v in env.items()) + "\n"
    )
    (place / "ssh").write_text(
        f"Host other\n  HostName 127.0.0.1\n  Port {port}\n  User {getpass.getuser()}\n  IdentityFile {place / 'me'}\n  IdentitiesOnly yes\n  IdentityAgent none\n  UserKnownHostsFile {place / 'known'}\n"
    )
    # ssh takes its settings from the real home folder. These go in with -F instead, so nobody's own file is touched.
    (place / "bin/ssh").write_text(f'#!/bin/sh\nexec /usr/bin/ssh -F {place / "ssh"} "$@"\n')
    (place / "bin/ssh").chmod(0o755)
    return ["/usr/sbin/sshd", "-D", "-e", "-f", str(place / "sshd")]


def pairs(files):
    """The sample again, with the right team as the better answer and another one as the worse."""
    teams = ["BILLING", "SHIPPING", "ACCOUNT", "PRODUCT", "SALES"]
    made = dict(files)
    for part in ("train", "practice"):
        rows = [json.loads(line) for line in Path(files[part]).read_text(encoding="utf-8").splitlines()]
        made[part] = str(place / f"pairs-{part}.jsonl")
        Path(made[part]).write_text("".join(json.dumps(dict(prompt=r["prompt"], chosen=r["response"], rejected=teams[teams.index(r["response"]) - 1])) + "\n" for r in rows), encoding="utf-8")
    return made


def result(task):
    while task["state"] in ("waiting", "running"):
        task = api.task(task["id"], 1)
    assert task["state"] == "done", task
    return task["result"]


def main():
    tool = sys.argv[1] if len(sys.argv) > 1 else "trl"
    command, log = prepare(), (place / "sshd.txt").open("w")
    server = subprocess.Popen(command, stderr=log)
    project = str(place / "project")
    try:
        time.sleep(1)
        found = api.add_computer("other", "other")
        assert found["system"] and found["uv"] and not found["trouble"], found
        print(f"connected: {found['system']}, {len(found['cards'])} NVIDIA cards", flush=True)
        quiet.wait()
        began = time.monotonic()
        run, cut, seen = result(api.begin(project, tool=tool, on="other", **api.sample()))["run"], None, set()
        while (row := api.run(project, run))["state"] not in ("finished", "failed", "stopped", "unknown"):
            if row["reason"] not in seen:
                seen.add(row["reason"])
                print(f"  {time.monotonic() - began:5.0f} s  {row['state']}: {row['reason']}", flush=True)
            if cut is None and (row["step"] or 0) >= 5:
                server.terminate()
                server.wait()
                cut = time.monotonic()
                print("  the connection is cut", flush=True)
            if cut and server.poll() is not None and time.monotonic() - cut > 8:
                server = subprocess.Popen(command, stderr=log)
                print("  the connection is back", flush=True)
            time.sleep(0.5)
        practice = row["answers"].get("practice") if row["answers"] else None
        print(f"{run} {row['state']} after {time.monotonic() - began:.0f} s, step {row['step']} of {row['totalSteps']}, practice {practice}", flush=True)
        assert row["state"] == "finished" and cut, row
        questions = [p.name for p in there.rglob("job/questions/*")]
        assert "practice.jsonl" in questions and "test.jsonl" not in questions, questions
        found = result(api.verdict(project, run))
        print(found["sentence"], flush=True)
        if tool != "trl":  # for DPO, TRL needs the model on this side too
            sample = api.sample()
            more = dict(sample, files=pairs(sample["files"]), settings=dict(maxSteps=15, evalEvery=15, learningRate=0.0005, maxNewTokens=8))
            run = result(api.begin(project, tool=tool, method="dpo", on="other", **more))["run"]
            while (row := api.run(project, run))["state"] not in ("finished", "failed", "stopped", "unknown"):
                time.sleep(0.5)
            print(f"{run} with pairs {row['state']}, practice loss {row['practiceLossBefore']} to {row['practiceLossAfter']}", flush=True)
            assert row["state"] == "finished" and row["practiceLossAfter"] < row["practiceLossBefore"], row
        print(json.dumps(dict(folder=str(place), right=[found["rightBefore"], found["rightAfter"]], seconds=round(time.monotonic() - began))))
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
