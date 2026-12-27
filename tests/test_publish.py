"""Local publisher checks. No signing keys or external calls."""

import hashlib
import io
import json
import zipfile

import pytest

from checks import publish

SHA = "a" * 40
TAG = "v1.2.3"


def archive(*names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in names:
            z.writestr(name, b"contents")
    data = buf.getvalue()
    return data, "sha256:" + hashlib.sha256(data).hexdigest()


def test_checksums_come_from_one_unchanged_artifact():
    raw, digest = archive("SHA256SUMS")
    assert publish.unpack_checksums(raw, digest) == b"contents"
    with pytest.raises(ValueError):
        publish.unpack_checksums(raw + b"x", digest)
    for paths in [("../SHA256SUMS",), ("SHA256SUMS", "extra")]:
        with pytest.raises(ValueError):
            publish.unpack_checksums(*archive(*paths))


@pytest.mark.parametrize("bad", ["1.2.3", "v01.2.3", "v1.2.3-rc1", "v1.2.3\n", "refs/tags/v1.2.3"])
def test_only_stable_tags(bad):
    with pytest.raises(ValueError):
        publish.version(bad)


def test_cannot_sign_a_different_draft_or_accept_a_changed_manifest():
    signed = b"local manifest"
    asset = dict(name=publish.MANIFEST, digest="sha256:" + hashlib.sha256(signed).hexdigest(),
                 size=len(signed), state="uploaded")
    sums = dict(name="SHA256SUMS")
    draft = dict(draft=True, prerelease=False, tag_name=TAG, target_commitish=SHA, assets=[sums, asset])
    assert publish.inspect_draft(draft, TAG, SHA, signed) == ([sums], True)
    for change in [dict(draft=False), dict(prerelease=True), dict(tag_name="v1.2.4"),
                   dict(target_commitish="main"), dict(assets=[sums, asset, asset]), dict(assets=[sums, asset | dict(state="new")])]:
        with pytest.raises(ValueError):
            publish.inspect_draft(draft | change, TAG, SHA, signed)
    for assets in [[], [asset], [sums, sums, asset]]:
        with pytest.raises(ValueError, match="SHA256SUMS"):
            publish.inspect_draft(draft | dict(assets=assets), TAG, SHA, signed)
    with pytest.raises(ValueError):
        publish.inspect_draft(draft, TAG, SHA, b"other")


def test_build_must_be_a_successful_push_of_the_intended_tag(monkeypatch):
    job = dict(id=17, event="push", head_branch=TAG, head_sha=SHA, status="completed",
               conclusion="success", html_url="https://example.test/")
    other = [job | dict(head_sha="other"), job | dict(event="workflow_dispatch"), job | dict(head_branch="main")]
    monkeypatch.setattr(publish, "api", lambda _: {"workflow_runs": [*other, job]})
    assert publish.wait_for_build(TAG, SHA) == 17
    job["conclusion"] = "failure"
    with pytest.raises(ValueError, match="Build failed"):
        publish.wait_for_build(TAG, SHA)


def test_verified_signature_precedes_publication_and_upload_is_checked(monkeypatch):
    calls = []
    draft = dict(draft=True, prerelease=False, tag_name=TAG, target_commitish=SHA, assets=[dict(name="SHA256SUMS")])
    monkeypatch.setattr(publish, "check_ref", lambda tag, sha: None)
    monkeypatch.setattr(publish, "checksums", lambda run_id, sha: b"trusted")
    monkeypatch.setattr(publish, "api", lambda path: {"tag_name": "v1.2.2"} if path == "releases/latest" else draft)

    def run(*args):
        if args[0] == "node":
            folder = args[3]
            assert (folder / "SHA256SUMS").read_bytes() == b"trusted"
            if "--key" in args:
                (folder / publish.MANIFEST).write_bytes(b"signed")
                calls.append("sign")
            else:
                calls.append("verify")
        elif args[2] == "view":
            return json.dumps({"databaseId": 5})
        elif args[2] == "upload":
            calls.append("upload")
            raw = args[4].read_bytes()
            draft["assets"].append(dict(name=publish.MANIFEST, size=len(raw), state="uploaded",
                                        digest="sha256:" + hashlib.sha256(raw).hexdigest()))
        elif args[2] == "edit":
            calls.append("publish")
        else:
            raise AssertionError(args)

    monkeypatch.setattr(publish, "run", run)
    publish.sign_and_publish(TAG, SHA, 17)
    assert calls == ["sign", "verify", "upload", "verify", "publish"]
