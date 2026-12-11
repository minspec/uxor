"""Unit tests for tools/contrast/check.py.

Run: python3 -B -m unittest tools/tests/test_contrast.py
"""

from pathlib import Path
import re
import unittest

from tools.contrast.check import check_contrast
from tools.lib.kit import read_utf8

REPO_ROOT = Path(__file__).resolve().parents[2]


def _kit_css() -> str:
    return read_utf8(REPO_ROOT / "theme/assets/styles/uxor.css")


class ContrastTest(unittest.TestCase):
    def test_theme_uxor_css_passes_every_wcag_contrast_pair_in_light_and_dark_modes(self) -> None:
        report = check_contrast(_kit_css())
        failed_msg = "\n".join(
            f"{r['theme']} {r['pair']['fg']}/{r['pair']['bg']}={r['value']:.2f}"
            for r in report["results"]
            if not r["ok"]
        )
        self.assertEqual(report["failures"], 0, failed_msg)
        self.assertGreater(len(report["results"]), 0)

    def test_overriding_only_uxor_brand_rethemes_brand_roles_and_preserves_wcag_contrast(self) -> None:
        css = _kit_css()
        base_results = check_contrast(css)["results"]
        base_light = next(
            r for r in base_results if r["theme"] == "light" and r["pair"]["fg"] == "fg-on-brand" and r["pair"]["bg"] == "brand"
        )
        base_dark = next(
            r for r in base_results if r["theme"] == "dark" and r["pair"]["fg"] == "fg-on-brand" and r["pair"]["bg"] == "brand"
        )
        hues = (
            "var(--color-emerald-700)",
            "var(--color-teal-700)",
            "var(--color-indigo-700)",
            "var(--color-violet-700)",
            "var(--color-rose-700)",
            "var(--color-orange-700)",
            "#0f766e",
            "#6d28d9",
        )
        for hue in hues:
            report = check_contrast(css, None, {"root": {"uxor-brand": hue}})
            bad = [
                f"{r['theme']} {r['pair']['fg']}/{r['pair']['bg']}={r['value']:.2f}<{r['pair']['min']}"
                for r in report["results"]
                if not r["ok"]
            ]
            self.assertEqual(report["failures"], 0, f"{hue} failed:\n" + "\n".join(bad))
            cur_light = next(
                r
                for r in report["results"]
                if r["theme"] == "light" and r["pair"]["fg"] == "fg-on-brand" and r["pair"]["bg"] == "brand"
            )
            cur_dark = next(
                r
                for r in report["results"]
                if r["theme"] == "dark" and r["pair"]["fg"] == "fg-on-brand" and r["pair"]["bg"] == "brand"
            )
            self.assertNotEqual(
                f"{cur_light['value']:.4f}",
                f"{base_light['value']:.4f}",
                f"--uxor-brand={hue} must change light brand contrast",
            )
            self.assertNotEqual(
                f"{cur_dark['value']:.4f}",
                f"{base_dark['value']:.4f}",
                f"--uxor-brand={hue} must change dark brand contrast",
            )

    def test_color_mix_rejects_low_contrast_pairs(self) -> None:
        css = """
            :root { --uxor-brand: #ffffff; }
            @theme {
                --color-brand: var(--uxor-brand);
                --color-fg-on-brand: color-mix(in oklch, var(--color-brand) 90%, black);
            }
            .dark {
                --color-brand: var(--uxor-brand);
            }
        """
        pairs = [{"fg": "fg-on-brand", "bg": "brand", "min": 4.5, "usage": "synthetic low-contrast check"}]
        report = check_contrast(css, pairs, {}, {})
        self.assertEqual(report["failures"], 2)

    def test_color_mix_rejects_translucent_and_out_of_range_weights(self) -> None:
        pairs = [{"fg": "fg", "bg": "bg", "min": 4.5, "usage": "synthetic weight validation"}]
        cases = (
            ("translucent sum < 100%", "color-mix(in oklch, black 1%, black 1%)", re.compile(r"translucent", re.IGNORECASE)),
            ("zero weights", "color-mix(in oklch, black 0%, white 0%)", re.compile(r"translucent", re.IGNORECASE)),
            ("percentage > 100%", "color-mix(in oklch, black 120%, white)", re.compile(r"invalid.*percentage", re.IGNORECASE)),
            (
                "negative percentage",
                "color-mix(in oklch, black -10%, white 100%)",
                re.compile(r"invalid.*percentage", re.IGNORECASE),
            ),
        )
        for label, mix, pattern in cases:
            css = f"@theme {{ --color-fg: {mix}; --color-bg: white; }} .dark {{}}"
            with self.subTest(label=label):
                with self.assertRaisesRegex(ValueError, pattern):
                    check_contrast(css, pairs, {}, {})
        over100 = "@theme { --color-fg: color-mix(in oklch, black 80%, black 80%); --color-bg: white; } .dark {}"
        self.assertEqual(check_contrast(over100, pairs, {}, {})["failures"], 0)


if __name__ == "__main__":
    unittest.main()
