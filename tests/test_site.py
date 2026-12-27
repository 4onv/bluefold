"""The website's refund demo should agree with the desktop sample."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from bluefold import api


@pytest.mark.skipif(not shutil.which("node"), reason="The website demo runs in JavaScript")
def test_site_refund_sample(place):
    script = """
        globalThis.window = {}
        require("./sample.js")
        const { cases, score } = window.bluefoldSample
        console.log(JSON.stringify({ cases, scores: [score(), score(2000), score(3000)] }))
    """
    site = Path(__file__).resolve().parents[1] / "site"
    demo = json.loads(subprocess.check_output(["node", "-e", script], cwd=site, timeout=10))

    api.example_traces(place)
    rows = api.compare_traces(place, "1.7", "1.8")
    assert len(rows) == 8
    for case, row in zip(demo["cases"], rows, strict=True):
        assert case["name"] == row["name"]
        for side in ("before", "after"):
            trace = api.trace(place, row[side]["id"])
            assert case["expected"] == trace["expected"]
            assert case[side] == trace["actual"]
            assert case["ms"] == trace["durationMs"]
            assert case["tokens"] == trace["inputTokens"] + trace["outputTokens"]

    for limit, score in zip((None, 2000, 3000), demo["scores"], strict=True):
        report = api.agent_scorecard(place, "1.7", "1.8", deadline_ms=limit)
        # The demo counts changes within the selected deadline, including late answers as failures.
        outcomes = [(r["before"]["budget"], r["after"]["budget"]) for r in report["rows"]]
        assert score == {
            "before": report["before"]["withinBudget"],
            "after": report["after"]["withinBudget"],
            "fixed": outcomes.count(("fail", "pass")),
            "regressed": outcomes.count(("pass", "fail")),
        }


def test_site_release_links():
    """Keep the static downloads in sync with the desktop version and the README."""
    import re

    root = Path(__file__).resolve().parents[1]
    version = json.loads((root / "desktop/package.json").read_text())["version"]
    html = (root / "site/index.html").read_text(encoding="utf-8")
    base = f"https://github.com/bluefold-ai/bluefold/releases/download/v{version}/"
    links = set(re.findall(r'href="([^"]+/releases/download/[^"]+)"', html))
    expected = {base + "SHA256SUMS"}
    for suffix in ("mac-arm64.dmg", "mac-x64.dmg", "win-x64.exe", "linux-x64.AppImage", "linux-x64.deb"):
        expected.add(base + f"Bluefold-{version}-{suffix}")
    assert links == expected
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert all(link in readme for link in links)
    assert f"Desktop release · {version}" in html


def test_community_links():
    """Check the contributor paths without contacting GitHub."""
    from html.parser import HTMLParser
    from urllib.parse import parse_qs, urlsplit

    class Page(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = set()
            self.ids = set()

        def handle_starttag(self, tag, attrs):
            fields = dict(attrs)
            if "id" in fields:
                self.ids.add(fields["id"])
            if tag == "a":
                self.links.add(fields["href"])

    root = Path(__file__).resolve().parents[1]
    page = Page()
    page.feed((root / "site/index.html").read_text(encoding="utf-8"))
    assert {"#community", "#example", "#download"} <= page.links
    repo = "https://github.com/bluefold-ai/bluefold/"
    assert {repo + "blob/main/ROADMAP.md", repo + "issues/1", repo + "issues/4"} <= page.links
    assert any('label:"good first issue"' in query
               for link in page.links if link.startswith(repo + "issues?")
               for query in parse_qs(urlsplit(link).query).get("q", []))
    templates = set()
    for link in page.links:
        if link.startswith("#"):
            assert link[1:] in page.ids
        if link.startswith(repo + "blob/main/"):
            assert (root / link.removeprefix(repo + "blob/main/").split("#")[0]).is_file()
        if link.startswith(repo + "issues/new?"):
            name, = parse_qs(urlsplit(link).query)["template"]
            assert (root / ".github/ISSUE_TEMPLATE" / name).is_file()
            templates.add(name)
    assert {"case.yml", "compatibility.yml"} <= templates
