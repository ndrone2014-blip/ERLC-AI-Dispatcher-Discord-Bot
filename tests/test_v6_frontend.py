"""v6.0: the dashboard's classic scripts share one global scope, so a top-level name declared twice either breaks a
whole script (const/let) or silently replaces another page's helper (function). Keep every top-level name unique."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "web" / "static"
DECL = re.compile(r"^(?:async\s+)?(?:function\*?|const|let|var|class)\s+([A-Za-z_$][\w$]*)", re.M)


def test_top_level_names_are_unique_across_dashboard_scripts():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r'<script src="/static/([\w.-]+\.js)', html)
    assert {"app.js", "pages-v6.js", "modpanel.js", "boot.js"} <= set(scripts) and scripts[-1] == "boot.js"
    owners: dict[str, str] = {}
    for name in scripts:
        for m in DECL.finditer((STATIC / name).read_text(encoding="utf-8")):
            assert m.group(1) not in owners, f"{m.group(1)} is declared in both {owners[m.group(1)]} and {name}"
            owners[m.group(1)] = name


def test_scripts_use_the_same_cache_busting_version():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    versions = set(re.findall(r'\?v=([\w.]+)"', html))
    assert len(versions) == 1
