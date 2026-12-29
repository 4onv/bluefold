"""Explicit, read-only Zotero desktop API access to the local user's collections."""

import http.client
import json
import re
import unicodedata

from .engine import Problem
from .engine.api import call
from .paper_sources import normalize_id

_KEY = re.compile(r"[A-Z0-9]{8}")
_PAGE = 50
_LIMIT = 2 * 1024 * 1024


def _request(path):
    # A direct connection to a numeric loopback address avoids proxies, DNS and redirects.
    client = http.client.HTTPConnection("127.0.0.1", 23119, timeout=5)
    try:
        client.request("GET", path, headers={"Zotero-API-Version": "3", "Accept": "application/json"})
        response = client.getresponse()
        if response.status == 403:
            raise Problem("Allow other applications to communicate with Zotero in Settings → Advanced.")
        if response.status != 200:
            raise Problem("Zotero could not return this page. Refresh collections and try again.")
        body = response.read(_LIMIT + 1)
        if len(body) > _LIMIT:
            raise Problem("The Zotero response exceeds 2 MiB. Try a smaller collection.")
        rows = json.loads(body)
        if not isinstance(rows, list) or len(rows) > _PAGE:
            raise ValueError
        total = response.getheader("Total-Results", "")
        return rows, int(total) if re.fullmatch("[0-9]{1,9}", total) else None
    except (OSError, http.client.HTTPException):
        raise Problem("Open Zotero on this computer and enable its local API in Settings → Advanced.") from None
    except (ValueError, RecursionError):
        raise Problem("Zotero returned an unexpected collection format.") from None
    finally:
        client.close()


def _label(value):
    if not isinstance(value, str):
        return ""
    return " ".join("".join(c for c in value[:500] if not unicodedata.category(c).startswith("C")).split())[:240]


def _arxiv(data):
    # Only a supported identifier reaches Research. Do not follow item or attachment links.
    candidates = [data.get("url"), data.get("archiveID")]
    if data.get("archive") == "arXiv":
        candidates.append(data.get("archiveLocation"))
    doi = data.get("DOI")
    if isinstance(doi, str) and (m := re.fullmatch(r"10\.48550/arxiv\.(.+)", doi.strip(), re.I)):
        candidates.append(m[1])
    ids = set()
    for value in candidates:
        try:
            ids.add(normalize_id(value))
        except Problem:
            continue
    bases = {identifier.split("v")[0] for identifier in ids}
    versions = {identifier for identifier in ids if "v" in identifier}
    if len(bases) == 1 and len(versions) <= 1:
        return next(iter(versions or bases))


@call
def zotero_library(collection=None, start=0, approved=False):
    """List one page of local collections or the arXiv references in a selected collection."""
    if approved is not True:
        raise Problem("Approve the local Zotero read first.", "needs_permission")
    if type(start) is not int or not 0 <= start <= 1_000_000:
        raise Problem("Choose a valid Zotero page.")
    if collection is not None and (not isinstance(collection, str) or not _KEY.fullmatch(collection)):
        raise Problem("Choose a Zotero collection.")
    path = "/api/users/0/collections"
    if collection:
        path += f"/{collection}/items/top"
    rows, total = _request(f"{path}?start={start}&limit={_PAGE}")
    items, seen = [], set()
    for row in rows:
        data = row.get("data") if isinstance(row, dict) else None
        if not isinstance(data, dict):
            continue
        if collection:
            if data.get("itemType") in ("note", "attachment", "annotation"):
                continue
            key = _arxiv(data)
            label = _label(data.get("title")) or key
        else:
            key = row.get("key")
            label = _label(data.get("name"))
            if not isinstance(key, str) or not _KEY.fullmatch(key):
                continue
        if key and label and key not in seen:
            items.append(dict(key=key, label=label))
            seen.add(key)
    more = bool(rows) and (start + len(rows) < total if total is not None else len(rows) == _PAGE)
    return dict(items=items, omitted=len(rows) - len(items), next=start + len(rows) if more else None)
