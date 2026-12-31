"""Every error code the server can send has a message on screen (errors.* in web/src/i18n), or is
handled by name in the web app. Without one the person sees only "something went wrong"
(found in the checks of 2026-12-30: 33 codes, e.g. a doctor already registered as an employee)."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAISE = re.compile(
    r"""(?:\berr|\b_err|\bPolicyError)\(\s*["']([a-z][a-z0-9_]+)["']|["']code["']\s*:\s*["']([a-z][a-z0-9_]+)["']"""
)


def test_every_error_code_has_a_message():
    web = ROOT / "web" / "src"
    if not web.exists():  # the API alone (e.g. inside its Docker image)
        return
    codes: dict[str, str] = {}
    for p in (ROOT / "api" / "app").rglob("*.py"):
        for m in RAISE.finditer(p.read_text(encoding="utf-8")):
            codes.setdefault(m.group(1) or m.group(2), p.name)
    for lang in ("ar", "en"):
        messages = json.loads((web / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))["errors"]
        source = "".join(f.read_text(encoding="utf-8") for f in web.rglob("*.ts*"))
        missing = sorted(
            f"{c} ({f})"
            for c, f in codes.items()
            if c not in messages and f"'{c}'" not in source and f'"{c}"' not in source
        )
        assert not missing, f"no {lang} message for: {', '.join(missing)}"
