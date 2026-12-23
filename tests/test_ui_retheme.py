"""The chat uses the AutoRocket OS look: OS blue primary, Inter (self-hosted), white surfaces, no violet/magenta brand gradients."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
BRAND_VIOLET = ("#7c3aed", "#c026d3", "#4f46e5", "#4f39f6", "#a5b4fc", "#f0abfc", "#6d28d9")


def _css() -> str:
    return (ROOT / "static" / "style.css").read_text(encoding="utf-8")


def _theme_blocks(css: str) -> str:
    """The token blocks: :root and the two [data-theme] blocks (everything that defines the brand colours)."""
    return "".join(m.group(0) for m in re.finditer(r"(?::root|\[data-theme=\"(?:light|dark)\"\])\{.*?\n\}", css, re.S))


def test_os_primary_token_is_defined_in_both_themes_with_a_hex_fallback():
    css = _css()
    for theme in ("light", "dark"):
        block = re.search(r'\[data-theme="' + theme + r'"\]\{.*?\n\}', css, re.S).group(0)
        assert "--primary:#1447e6;--primary:oklch(0.488 0.243 264.376)" in block, theme
        assert "--on-primary:#fff" in block
    assert "oklch(0.141 0.005 285.823)" in css and "oklch(0.92 0.004 286.32)" in css  # OS foreground / border tokens


def test_no_violet_or_magenta_brand_colours_and_no_gradient_token():
    css = _css()
    blocks = _theme_blocks(css)
    assert blocks and "--primary" in blocks
    for h in BRAND_VIOLET:
        assert h not in blocks.lower(), h
        assert h not in css.lower(), h  # not in any rule of the stylesheet either
    assert "--grad" not in css and "--glow" not in css  # the old gradient / glow tokens are gone
    assert "rgba(124,58,237" not in css  # violet shadows
    body = re.search(r"\nbody\{.*?\}", css).group(0)
    assert "gradient" not in body and "backdrop" not in body


def test_no_glass_blur_except_the_modal_scrim():
    css = _css()
    uses = [m.start() for m in re.finditer(r"backdrop-filter:blur", css)]
    assert uses, "the modal scrim keeps its blur"
    for i in uses:
        rule = css[css.rfind("\n", 0, i) + 1: css.find("\n", i)]
        assert rule.lstrip().startswith(".modal-back{"), rule[:80]


def test_agent_tiles_use_the_os_boardroom_accents():
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    block = js[js.index("const AGENT_STYLE"): js.index("};", js.index("const AGENT_STYLE")) + 2]
    for key, c1, c2 in (("cfo", "#fbbf24", "#eab308"), ("accountant", "#14b8a6", "#0891b2"), ("coo", "#3b82f6", "#0284c7"), ("hr", "#8b5cf6", "#c026d3"),
                        ("sales", "#10b981", "#16a34a"), ("purchase", "#f97316", "#ef4444"), ("implementer", "#6366f1", "#9333ea"), ("strategy", "#f43f5e", "#db2777"),
                        ("super", "#334155", "#0f172a")):
        assert re.search(key + r": \{ i: \"\w+\", c1: \"" + c1 + r"\", c2: \"" + c2 + '"', block), key
    assert '"#4f46e5"' not in js and "#4f39f6" not in js  # no old brand colour left in fallbacks, charts or the PDF report


def test_inter_is_declared_and_self_hosted():
    css = _css()
    assert '@font-face{font-family:"Inter"' in css and '--font:"Inter",' in css
    c = TestClient(__import__("app.main", fromlist=["app"]).app)
    for f in ("inter-latin-wght-normal.woff2", "inter-latin-ext-wght-normal.woff2"):
        assert f"/vendor/fonts/{f}" in css
        r = c.get(f"/vendor/fonts/{f}")
        assert r.status_code == 200 and r.content[:4] == b"wOF2" and r.headers["content-type"].startswith("font/woff2"), f
    assert (ROOT / "static" / "vendor" / "fonts" / "OFL-LICENSE.txt").read_text(encoding="utf-8").count("Open Font License") >= 1
    assert "fonts.googleapis" not in css and "fonts.gstatic" not in css  # nothing external
