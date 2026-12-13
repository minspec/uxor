#!/usr/bin/env python3
"""Token contrast gate for theme/assets/styles/uxor.css.

Resolves the color roles of theme/assets/styles/uxor.css (root seed, light: @theme, dark: .dark)
through Tailwind's palette (tools/contrast/tailwind-palette.json, OKLCH) and CSS
color-mix(in oklch, ...), converts them to sRGB and checks every pair of config/tests/contrast-pairs.json against its
WCAG 2 contrast minimum, in both themes. Exits 1 on any failure.

Usage: python3 -I -B tools/contrast/check.py [theme/assets/styles/uxor.css]
"""

from decimal import Decimal, ROUND_HALF_UP
import math
from pathlib import Path
import re
import sys
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = str(_SCRIPT_DIR.parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.config import CONTRAST_PAIRS_CONFIG_REL  # noqa: E402
from tools.lib.kit import REPO_ROOT, load_strict_json, read_utf8  # noqa: E402

DEFAULT_PAIRS: list[dict[str, Any]] = load_strict_json(REPO_ROOT / CONTRAST_PAIRS_CONFIG_REL)

_CACHED_PALETTE: dict[str, str] | None = None

_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_DECL_RE = re.compile(r"--([\w-]+)\s*:\s*([^;]+);", re.ASCII)
_TRAILING_MIX_RE = re.compile(r"^(.*\S)\s+(-?[\d.]+)%\Z")
_LEADING_MIX_RE = re.compile(r"^(-?[\d.]+)%\s+(\S.*)\Z")
_VAR_RE = re.compile(r"^var\(\s*--([\w-]+)\s*\)\Z", re.ASCII)
_COLOR_MIX_RE = re.compile(r"^color-mix\(\s*in\s+oklch\s*,([\s\S]+)\)\Z", re.IGNORECASE)
_HEX_RE = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{6})\Z", re.IGNORECASE)
_OKLCH_RE = re.compile(r"^oklch\(\s*([\d.]+)%\s+([\d.]+)\s+([\d.]+)\s*\)\Z")


def default_palette() -> dict[str, str]:
    global _CACHED_PALETTE
    if _CACHED_PALETTE is None:
        data = load_strict_json(_SCRIPT_DIR / "tailwind-palette.json")
        _CACHED_PALETTE = data["colors"]
    return _CACHED_PALETTE


def _strip_comments(css: str) -> str:
    return _COMMENT_RE.sub("", css)


def _declarations(css: str) -> dict[str, str]:
    return {match.group(1): match.group(2).strip() for match in _DECL_RE.finditer(_strip_comments(css))}


def _block(css: str, selector: str, *, optional: bool = False) -> str:
    clean = _strip_comments(css)
    pattern = re.compile(rf"(?:^|[\s{{}};]){re.escape(selector)}\s*\{{")
    match = pattern.search(clean)
    if match is None:
        if optional:
            return ""
        raise ValueError(f'No "{selector} {{" block in stylesheet')
    open_idx = clean.index("{", match.start())
    depth = 0
    for idx in range(open_idx, len(clean)):
        ch = clean[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return clean[open_idx : idx + 1]
    raise ValueError(f'Unclosed "{selector}" block')


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c: float) -> float:
    raw = 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055
    return min(1.0, max(0.0, raw))


def _rgb_to_oklch(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    lr, lg, lb = _srgb_to_linear(rgb[0]), _srgb_to_linear(rgb[1]), _srgb_to_linear(rgb[2])
    l_val = math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb)
    m_val = math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb)
    s_val = math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb)
    L = 0.2104542553 * l_val + 0.7936177850 * m_val - 0.0040720468 * s_val
    a = 1.9779984951 * l_val - 2.4285922050 * m_val + 0.4505937099 * s_val
    bv = 0.0259040371 * l_val + 0.7827717662 * m_val - 0.8086757660 * s_val
    C = math.hypot(a, bv)
    H = math.nan if C < 1e-6 else ((math.atan2(bv, a) * 180.0) / math.pi + 360.0) % 360.0
    return (L, C, H)


def _oklch_to_rgb(oklch: tuple[float, float, float]) -> tuple[float, float, float]:
    L, C, H = oklch
    h = 0.0 if math.isnan(H) else (H * math.pi) / 180.0
    a, bv = C * math.cos(h), C * math.sin(h)
    l_val = (L + 0.3963377774 * a + 0.2158037573 * bv) ** 3
    m_val = (L - 0.1055613458 * a - 0.0638541728 * bv) ** 3
    s_val = (L - 0.0894841775 * a - 1.291485548 * bv) ** 3
    return (
        _linear_to_srgb(4.0767416621 * l_val - 3.3077115913 * m_val + 0.2309699292 * s_val),
        _linear_to_srgb(-1.2684380046 * l_val + 2.6097574011 * m_val - 0.3413193965 * s_val),
        _linear_to_srgb(-0.0041960863 * l_val - 0.7034186147 * m_val + 1.707614701 * s_val),
    )


def _split_top_level(text: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:idx].strip())
            start = idx + 1
    parts.append(text[start:].strip())
    return parts


def _parse_float(token: str) -> float:
    try:
        return float(token)
    except ValueError:
        return math.nan


def _parse_mix_arg(arg: str) -> tuple[str, float | None]:
    trailing = _TRAILING_MIX_RE.match(arg)
    if trailing is not None:
        return (trailing.group(1).strip(), _parse_float(trailing.group(2)))
    leading = _LEADING_MIX_RE.match(arg)
    if leading is not None:
        return (leading.group(2).strip(), _parse_float(leading.group(1)))
    return (arg.strip(), None)


def _mix_oklch(
    c1: tuple[float, float, float],
    w1: float,
    c2: tuple[float, float, float],
    w2: float,
) -> tuple[float, float, float]:
    total = w1 + w2
    p1 = w1 / total
    p2 = w2 / total
    L = c1[0] * p1 + c2[0] * p2
    C = c1[1] * p1 + c2[1] * p2
    if math.isnan(c1[2]) and math.isnan(c2[2]):
        H = math.nan
    elif math.isnan(c1[2]):
        H = c2[2]
    elif math.isnan(c2[2]):
        H = c1[2]
    else:
        d = c2[2] - c1[2]
        if d > 180.0:
            d -= 360.0
        if d < -180.0:
            d += 360.0
        H = (c1[2] + d * p2 + 360.0) % 360.0
    return (L, C, H)


def _eval_to_oklch(
    value: str,
    scope: dict[str, str],
    palette: dict[str, str],
    seen: set[str],
) -> tuple[float, float, float]:
    trimmed = value.strip()
    if trimmed == "white":
        return (1.0, 0.0, math.nan)
    if trimmed == "black":
        return (0.0, 0.0, math.nan)

    match = _VAR_RE.match(trimmed)
    if match is not None:
        return _resolve_oklch(match.group(1), scope, palette, set(seen))

    match = _COLOR_MIX_RE.match(trimmed)
    if match is not None:
        args = _split_top_level(match.group(1))
        if len(args) != 2:
            raise ValueError(f'Unsupported color-mix arguments "{trimmed}"')
        color_a, p1 = _parse_mix_arg(args[0])
        color_b, p2 = _parse_mix_arg(args[1])
        if p1 is None and p2 is None:
            p1, p2 = 50.0, 50.0
        elif p1 is None:
            assert p2 is not None
            p1 = 100.0 - p2
        elif p2 is None:
            p2 = 100.0 - p1
        if not math.isfinite(p1) or not math.isfinite(p2) or p1 < 0 or p2 < 0 or p1 > 100 or p2 > 100:
            raise ValueError(f'Invalid color-mix percentages in "{trimmed}"')
        if p1 + p2 < 100:
            total_pct = int(p1 + p2) if (p1 + p2).is_integer() else p1 + p2
            raise ValueError(f'Unsupported translucent color-mix (weights sum to {total_pct}% < 100%) in "{trimmed}"')
        return _mix_oklch(
            _eval_to_oklch(color_a, scope, palette, seen),
            p1,
            _eval_to_oklch(color_b, scope, palette, seen),
            p2,
        )

    match = _HEX_RE.match(trimmed)
    if match is not None:
        raw_hex = match.group(1)
        hex_str = "".join(ch + ch for ch in raw_hex) if len(raw_hex) == 3 else raw_hex
        return _rgb_to_oklch(
            (
                int(hex_str[0:2], 16) / 255.0,
                int(hex_str[2:4], 16) / 255.0,
                int(hex_str[4:6], 16) / 255.0,
            )
        )

    match = _OKLCH_RE.match(trimmed)
    if match is not None:
        return (float(match.group(1)) / 100.0, float(match.group(2)), float(match.group(3)))

    raise ValueError(f'Unsupported color value "{trimmed}"')


def _resolve_oklch(
    prop_name: str,
    scope: dict[str, str],
    palette: dict[str, str],
    seen: set[str] | None = None,
) -> tuple[float, float, float]:
    visited = set() if seen is None else seen
    if prop_name in visited:
        raise ValueError(f'Circular color "{prop_name}"')
    visited.add(prop_name)
    value = scope.get(prop_name)
    if value is None:
        value = palette.get(prop_name)
    if value is None:
        raise ValueError(f'Unknown color "{prop_name}"')
    return _eval_to_oklch(value, scope, palette, visited)


def _luminance(rgb: tuple[float, float, float]) -> float:
    r, g, b = _srgb_to_linear(rgb[0]), _srgb_to_linear(rgb[1]), _srgb_to_linear(rgb[2])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(fg_oklch: tuple[float, float, float], bg_oklch: tuple[float, float, float]) -> float:
    lum_fg = _luminance(_oklch_to_rgb(fg_oklch))
    lum_bg = _luminance(_oklch_to_rgb(bg_oklch))
    hi, lo = (lum_fg, lum_bg) if lum_fg >= lum_bg else (lum_bg, lum_fg)
    return (hi + 0.05) / (lo + 0.05)


def format_fixed2(value: float) -> str:
    """Format a float to 2 decimal places using half-up rounding to match JS Number.toFixed(2)."""
    return str(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def check_contrast(
    kit_css: str,
    pairs: list[dict[str, Any]] | None = None,
    overrides: dict[str, dict[str, str]] | None = None,
    palette: dict[str, str] | None = None,
) -> dict[str, Any]:
    active_pairs = DEFAULT_PAIRS if pairs is None else pairs
    active_overrides = overrides or {}
    active_palette = default_palette() if palette is None else palette

    root_vars = _declarations(_block(kit_css, ":root", optional=True))
    theme_vars = _declarations(_block(kit_css, "@theme"))
    dark_vars = _declarations(_block(kit_css, ".dark"))

    light = {
        **root_vars,
        **theme_vars,
        **active_overrides.get("root", {}),
        **active_overrides.get("light", {}),
    }
    scopes = {
        "light": light,
        "dark": {
            **light,
            **dark_vars,
            **active_overrides.get("root", {}),
            **active_overrides.get("dark", {}),
        },
    }

    results: list[dict[str, Any]] = []
    failures = 0
    for pair in active_pairs:
        for theme in pair.get("themes") or ("light", "dark"):
            value = _ratio(
                _resolve_oklch(f"color-{pair['fg']}", scopes[theme], active_palette),
                _resolve_oklch(f"color-{pair['bg']}", scopes[theme], active_palette),
            )
            ok = value >= pair["min"]
            if not ok:
                failures += 1
            results.append({"ok": ok, "theme": theme, "value": value, "pair": pair})
    return {"failures": failures, "results": results}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    css_path = Path(args[0]) if args else Path(_REPO_ROOT) / "theme/assets/styles/uxor.css"
    kit_css = read_utf8(css_path)
    report = check_contrast(kit_css)
    for item in report["results"]:
        pair = item["pair"]
        badge = "ok  " if item["ok"] else "FAIL"
        print(
            f"{badge} {item['theme']:<5} {format_fixed2(item['value']):>5} ≥ {pair['min']}  "
            f"{pair['fg']} on {pair['bg']}  ({pair['usage']})"
        )
    failures = report["failures"]
    if failures:
        print(f"\n{failures} pair(s) below their minimum.")
        return 1
    print(f"\nAll {len(DEFAULT_PAIRS)} pairs pass in both themes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
