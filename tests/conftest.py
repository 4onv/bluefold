"""The engine's stand-in for TRL, and a stand-in for an agent. No model and no account is used."""

import json
import stat
import sys

import pytest

from .engine.conftest import REVISION, ft, new, place, shop, write  # noqa: F401 - fixtures for the tests in this folder

FAKE = """#!{python}
import json, os, pathlib, sys
here = pathlib.Path({folder!r})
n = len(list(here.glob("prompt-*.txt"))) + 1
(here / f"prompt-{{n}}.txt").write_text(sys.stdin.read())
(here / f"seen-{{n}}.json").write_text(json.dumps(dict(argv=sys.argv[1:], cwd=os.getcwd(), files=sorted(os.listdir(".")))))
look = here / "look.txt"
if look.exists():
    try:
        (here / "read.txt").write_text(open(look.read_text()).read())
    except OSError as e:
        (here / "read.txt").write_text(f"refused: {{e}}")
plan = json.loads((here / "plan.json").read_text())
answer = plan[min(n, len(plan)) - 1]
print(answer if isinstance(answer, str) else json.dumps(answer))
"""


class FakeAgent:
    """An agent of the user's own, from agents.json. It answers what the test planned, and keeps every question."""

    def __init__(self, folder, home):
        self.folder = folder
        program = folder / "planner"
        program.write_text(FAKE.format(python=sys.executable, folder=str(folder)))
        program.chmod(program.stat().st_mode | stat.S_IXUSR)
        home.mkdir(exist_ok=True)
        (home / "agents.json").write_text(json.dumps({"planner": {"name": "Planner", "command": [str(program)]}}))

    def plan(self, *answers):
        (self.folder / "plan.json").write_text(json.dumps(answers))

    def prompts(self):
        return [(self.folder / f"prompt-{i + 1}.txt").read_text() for i in range(len(list(self.folder.glob("prompt-*.txt"))))]


@pytest.fixture
def planner(place, tmp_path_factory):  # noqa: F811
    return FakeAgent(tmp_path_factory.mktemp("agent"), place / "home")


def propose(reason="A larger step should learn faster.", **settings):
    return dict(stop=False, reason=reason, settings=settings)
