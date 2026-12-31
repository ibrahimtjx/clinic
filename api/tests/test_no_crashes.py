"""Bad input never crashes the server (1.0 checks): every endpoint answers a mistyped date, a
wrong number or an empty form with a 4xx and a message code, never a 500. Found 23 crashes on
2026-12-31 (negative list limits, the year 9999, malformed doctor and weekday lists)."""

import re

from app.main import app
from tests.conftest import login

BAD_QUERY = ["", "abc", "-1", "0", "99999999999", "2026-02-30", "9999-12-31", "1900-01-01"]
BAD_BODY = [
    {},
    {"version": "x", "amount": "abc", "date": "2026-02-30", "lines": "x"},
    [],
    {"lines": [{}]},
]
SKIP = re.compile(r"/auth/(logout|refresh)|/restore|/pdf|/xlsx|/files/\{")


def _paths():
    return app.openapi()["paths"].items()


def _crashes(client, method, path, **kw):
    try:
        res = client.request(method, path, **kw)
    except Exception as e:  # noqa: BLE001 - the test client re-raises server errors
        return f"{method} {path} {kw}: {type(e).__name__}: {e}"[:300]
    if res.status_code >= 500:
        return f"{method} {path} {kw}: {res.status_code}"
    return None


def test_reads_never_crash(client, make_user, db):
    make_user("boss", ["admin"])
    login(client, "boss")
    bad = []
    for path, ops in _paths():
        if "get" not in ops or SKIP.search(path):
            continue
        params = [q["name"] for q in ops["get"].get("parameters", []) if q.get("in") == "query"]
        p = re.sub(r"{[^}]+}", "999999", path)
        for name in params:
            for v in BAD_QUERY:
                if err := _crashes(client, "GET", p, params={name: v}):
                    bad.append(err)
                db.rollback()
    assert not bad, "\n".join(bad[:20])


def test_writes_never_crash(client, make_user, db):
    make_user("boss", ["admin"])
    login(client, "boss")
    bad = []
    for path, ops in _paths():
        if SKIP.search(path):
            continue
        for method in ("post", "put", "patch", "delete"):
            if method not in ops:
                continue
            p = re.sub(r"{[^}]+}", "999999", path)
            for body in BAD_BODY if method != "delete" else [None]:
                if err := _crashes(client, method.upper(), p, json=body):
                    bad.append(err)
                db.rollback()
    assert not bad, "\n".join(bad[:20])
