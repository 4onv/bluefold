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


@pytest.mark.skipif(not shutil.which("node"), reason="The website demo runs in JavaScript")
@pytest.mark.parametrize("policy", ["retry", "unknown"])
def test_site_stability(place, policy):
    script = """
        globalThis.window = {}
        require("./stability.js")
        console.log(JSON.stringify(window.bluefoldStability))
    """
    site = Path(__file__).resolve().parents[1] / "site"
    demo = json.loads(subprocess.check_output(["node", "-e", script], cwd=site, timeout=10))

    api.example_traces(place)
    source = next(t for t in api.traces(place) if t["version"] == "1.7" and t["name"] == "RF-018")
    job = api.try_refund_fix(place, source["id"], source["revision"], policy)
    rows = api.workflow_stability(place, job["version"])["rows"]
    report = api.decision_report(place, "1.7", job["version"], plan_id=source["id"])
    assert demo[policy] == {
        "status": report["status"],
        "rows": [{"name": r["name"], "outcomes": r["outcomes"]} for r in sorted(rows, key=lambda r: r["name"])],
        "markdown": report["markdown"],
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
    assert f"New in {version}" in html


def test_workspace_tour():
    """Keep the four desktop steps and their screenshots in sync with the README."""
    from html.parser import HTMLParser

    class Tour(HTMLParser):
        def __init__(self):
            super().__init__()
            self.views = {}
            self.workflows = {}
            self.current = None

        def handle_starttag(self, tag, attrs):
            fields = dict(attrs)
            if tag == "details" and "data-view" in fields:
                self.views[fields["id"]] = fields["data-view"]
            if tag == "article" and fields.get("class") == "path":
                self.current = fields["id"]
            if tag == "img" and self.current:
                assert fields.get("alt")
                self.workflows[self.current] = fields["src"]

        def handle_endtag(self, tag):
            if tag == "article":
                self.current = None

    root = Path(__file__).resolve().parents[1]
    tour = Tour()
    tour.feed((root / "site/index.html").read_text(encoding="utf-8"))
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert set(tour.workflows) == {"connect", "train", "inference", "research"}
    for src in tour.workflows.values():
        assert (root / "site" / src).is_file()
        assert f"](site/{src})" in readme
    steps = ["evaluate", "diagnose", "improve", "verify"]
    assert list(tour.views)[:4] == steps
    for step, view in tour.views.items():
        image = f"site/assets/{view}.png"
        assert (root / image).is_file()
        if step in steps:
            assert f"]({image})" in readme


def test_community_links():
    """Check the contributor paths without contacting GitHub."""
    from html.parser import HTMLParser
    from urllib.parse import parse_qs, urlsplit

    class Page(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = set()
            self.ids = set()
            self.star_links = []
            self.anchor = None

        def handle_starttag(self, tag, attrs):
            fields = dict(attrs)
            if "id" in fields:
                self.ids.add(fields["id"])
            if tag == "a" and "href" in fields:
                self.links.add(fields["href"])
                self.anchor = fields["href"]

        def handle_data(self, data):
            if self.anchor is not None and data.strip().startswith("Star "):
                self.star_links.append((data.strip(), self.anchor))

        def handle_endtag(self, tag):
            if tag == "a":
                self.anchor = None

    root = Path(__file__).resolve().parents[1]
    def read_page(path):
        page = Page()
        page.feed((root / "site" / path).read_text(encoding="utf-8"))
        assert all(link[1:] in page.ids for link in page.links if link.startswith("#"))
        return page

    page = read_page("index.html")
    projects = read_page("community/index.html")
    paper = read_page("paper/index.html")
    replay = "paper/?k=3&q=Q08#order"
    assert {"community/", replay} <= page.links
    assert {"../" + replay, "../#stability"} <= projects.links
    assert {"areas", "review"} <= projects.ids and "order" in paper.ids
    assert {"#community", "#stability", "#example", "#download", "#experiment"} <= page.links
    assert {"#connect", "#train", "#inference", "#research"} <= page.links
    repo = "https://github.com/bluefold-ai/bluefold/"
    hero = ("Star on GitHub", repo.rstrip("/"))
    result = ("Star Bluefold on GitHub", repo.rstrip("/"))
    assert hero in page.star_links and result in page.star_links
    assert paper.star_links.count(result) == 2  # Sample vote and reversed order.
    assert {repo + "blob/main/ROADMAP.md", repo + "issues/1", repo + "issues/4"} <= page.links
    assert any('label:"good first issue"' in query
               for link in page.links if link.startswith(repo + "issues?")
               for query in parse_qs(urlsplit(link).query).get("q", []))
    assert repo + "issues/7" in paper.links
    assert {repo + "issues/" + n for n in ("7", "8", "9")} <= projects.links
    assert repo + "blob/main/MAINTAINERS.md" in projects.links
    templates = set()
    for link in page.links | projects.links:
        if link.startswith(repo + "blob/main/"):
            assert (root / link.removeprefix(repo + "blob/main/").split("#")[0]).is_file()
        if link.startswith(repo + "issues/new?"):
            name, = parse_qs(urlsplit(link).query)["template"]
            assert (root / ".github/ISSUE_TEMPLATE" / name).is_file()
            templates.add(name)
    assert {"case.yml", "compatibility.yml", "experiment.yml", "review.yml"} <= templates
