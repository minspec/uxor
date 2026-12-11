"""Tests for tools/recipe_contracts.py: proves detection of missing direct manifest dependencies,
invalid component prop/CVA values, forwarded allowlist mismatches, string booleans, duplicate
form_errors(form) alongside form_widget(form), app.flashes under layouts/*, data-turbo-temporary,
and logout_path() leaks — plus verifies the real kit passes cleanly.

Run: python3 -I -B -m unittest tools/tests/test_recipe_contracts.py
"""

import unittest

from tools.lib.kit import REPO_ROOT
from tools.recipe_contracts import (
    check_recipe_contracts,
    load_kit_contracts,
    load_locked_composer_versions,
    parse_component_schema,
    satisfies_composer_constraint,
)

BASE_BADGE = {
    "manifest": {
        "dependencies": {
            "recipe": ["attributes"],
            "composer": [
                "twig/extra-bundle",
                "symfony/ux-twig-component:^3.5",
                "twig/html-extra:^3.24.0",
                "tales-from-a-dev/twig-tailwind-extra:^1.3.0",
            ],
        },
    },
    "files": {
        "templates/components/Badge.html.twig": """
{%- props
    ## 'brand'|'gray'|'success' Variant.
    variant = 'brand',
    ## 'default'|'lg' Size.
    size = 'default',
    ## boolean Dismissible flag.
    dismissible = false
-%}
{%- set attributes = attributes|uxor_safe_attributes -%}
{%- set style = html_cva(base: 'inline-flex', variants: { variant: { brand: 'a', gray: 'b', success: 'c' }, size: { default: 'px-1.5', lg: 'px-2' } }) -%}
<span class="{{ style.apply({variant: variant, size: size})|tailwind_classes }}"></span>""",
    },
    "readme": None,
}

BASE_ATTRIBUTES = {"manifest": {}, "files": {}, "readme": None}


class RecipeContractsTest(unittest.TestCase):
    def test_parse_component_schema_reads_props_doc_enums_boolean_flags_and_cva_variant_keys(self) -> None:
        schema = parse_component_schema(BASE_BADGE["files"]["templates/components/Badge.html.twig"])
        self.assertEqual(schema["props"]["size"]["enum_values"], ["default", "lg"])
        self.assertIs(schema["props"]["dismissible"]["is_boolean"], True)
        self.assertEqual(schema["cva_variants"]["variant"], ["brand", "gray", "success"])

    def test_healthy_kit_passes_with_zero_problems(self) -> None:
        kit = {
            "attributes": BASE_ATTRIBUTES,
            "badge": BASE_BADGE,
            "card": {
                "manifest": {
                    "dependencies": {
                        "recipe": ["badge"],
                        "composer": ["symfony/ux-twig-component:^3.5", "symfony/ux-icons"],
                    },
                },
                "files": {
                    "templates/components/Card.html.twig": """
{%- props variant = 'brand' -%}
{%- set _v = variant in ['brand', 'gray'] ? variant : 'brand' -%}
<twig:Badge :variant="_v" size="default" :dismissible="true" />
<twig:ux:icon name="lucide:check" />""",
                },
                "readme": '```twig\n<twig:Badge variant="gray" size="lg" :dismissible="false" />\n```',
            },
        }
        self.assertEqual(check_recipe_contracts(kit), [])

    def test_catches_invalid_literal_prop_enum_values_in_templates_and_readmes(self) -> None:
        kit = {
            "attributes": BASE_ATTRIBUTES,
            "badge": BASE_BADGE,
            "panel": {
                "manifest": {"dependencies": {"recipe": ["badge"], "composer": ["symfony/ux-twig-component:^3.5"]}},
                "files": {"templates/components/Panel.html.twig": '<twig:Badge variant="brand" size="sm" />'},
                "readme": '```twig\n<twig:Badge size="sm" />\n```',
            },
        }
        problems = check_recipe_contracts(kit)
        self.assertEqual(len(problems), 2)
        self.assertRegex(problems[0], r'size="sm".*expected one of: default, lg')
        self.assertRegex(problems[1], r'README\.md#fence-1.*size="sm"')

    def test_catches_invalid_values_inside_allowlists_forwarded_to_child_component(self) -> None:
        kit = {
            "attributes": BASE_ATTRIBUTES,
            "badge": BASE_BADGE,
            "panel": {
                "manifest": {"dependencies": {"recipe": ["badge"], "composer": ["symfony/ux-twig-component:^3.5"]}},
                "files": {
                    "templates/components/Panel.html.twig": """
{%- set _v = feedbackVariant in ['brand', 'info'] ? feedbackVariant : 'brand' -%}
<twig:Badge :variant="_v" />""",
                },
                "readme": None,
            },
        }
        problems = check_recipe_contracts(kit)
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], r"forwards unsupported value\(s\) \[info\]")

    def test_catches_string_true_false_passed_to_boolean_props(self) -> None:
        kit = {
            "attributes": BASE_ATTRIBUTES,
            "badge": BASE_BADGE,
            "panel": {
                "manifest": {"dependencies": {"recipe": ["badge"], "composer": ["symfony/ux-twig-component:^3.5"]}},
                "files": {"templates/components/Panel.html.twig": '<twig:Badge dismissible="true" />'},
                "readme": None,
            },
        }
        problems = check_recipe_contracts(kit)
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], r'use :dismissible="true"')

    def test_catches_missing_direct_recipe_and_composer_dependencies_including_ux_icons(self) -> None:
        kit = {
            "attributes": BASE_ATTRIBUTES,
            "badge": BASE_BADGE,
            "panel": {
                "manifest": {"dependencies": {"recipe": [], "composer": []}},
                "files": {
                    "templates/components/Panel.html.twig": """
{%- set attributes = attributes|uxor_safe_attributes -%}
<twig:Badge /><twig:ux:icon name="lucide:check" /><div class="{{ 'p-4'|tailwind_classes }}"></div>""",
                },
                "readme": None,
            },
        }
        problems = check_recipe_contracts(kit)
        self.assertTrue(any('missing direct recipe dependency "attributes"' in p for p in problems))
        self.assertTrue(any('missing direct recipe dependency "badge"' in p for p in problems))
        self.assertTrue(any('missing direct composer dependency "symfony/ux-icons"' in p for p in problems))
        self.assertTrue(any('missing direct composer dependency "symfony/ux-twig-component"' in p for p in problems))
        self.assertTrue(
            any('missing direct composer dependency "tales-from-a-dev/twig-tailwind-extra"' in p for p in problems)
        )

    def test_catches_duplicate_form_errors_app_flashes_data_turbo_temporary_and_logout_path_url(self) -> None:
        kit = {
            "attributes": BASE_ATTRIBUTES,
            "bad": {
                "manifest": {"dependencies": {"recipe": [], "composer": []}},
                "files": {
                    "templates/components/Bad.html.twig": """
<div data-turbo-temporary>{{ form_errors(form) }}{{ form_widget(form) }}<a href="{{ logout_url() }}">Out</a></div>""",
                },
                "readme": "\n".join(
                    [
                        "```twig",
                        "{% extends 'layouts/settings.html.twig' %}",
                        '<twig:Bad :feedback="app.flashes(\'success\')|first" :logoutAction="logout_path()" />',
                        "```",
                        "```twig",
                        '<a href="{{ logout_url() }}">Sign out</a>',
                        "```",
                    ]
                ),
            },
        }
        problems = check_recipe_contracts(kit)
        self.assertTrue(any("data-turbo-temporary" in p for p in problems))
        self.assertTrue(any("form_errors(form) alongside form_widget(form)" in p for p in problems))
        self.assertTrue(any("app.flashes inside a template extending layouts/*" in p for p in problems))
        self.assertTrue(any("Bad.html.twig" in p and "logout_url()" in p for p in problems))
        self.assertTrue(any("README.md#fence-1" in p and "logout_path()" in p for p in problems))
        self.assertTrue(any("README.md#fence-2" in p and "logout_url()" in p for p in problems))

    def test_enforces_same_origin_policy_on_post_form_actions_and_blocks_secret_values_in_copy_button(self) -> None:
        base_copy = {
            "manifest": {"dependencies": {"recipe": ["attributes"], "composer": ["symfony/ux-twig-component:^3.5"]}},
            "files": {
                "templates/components/CopyButton.html.twig": "{%- props value = null, target = null -%}<span></span>",
            },
            "readme": None,
        }
        failing_kit = {
            "attributes": BASE_ATTRIBUTES,
            "copy-button": base_copy,
            "badform": {
                "manifest": {
                    "dependencies": {"recipe": ["attributes", "copy-button"], "composer": ["symfony/ux-twig-component:^3.5"]}
                },
                "files": {
                    "templates/components/BadForm.html.twig": """
{%- set _http_action = action|uxor_safe_url('http', null) -%}
{%- if _http_action is not null -%}
<form action="{{ _http_action }}" method="post"><input type="hidden" name="_token" value="{{ token }}"></form>
{%- endif -%}
<form method="post" action="{{ rawAction }}"><input type="hidden" name="_token" value="{{ token }}"></form>
{%- set _unguarded = action|uxor_safe_url('same_origin', null) -%}
<form action="{{ _unguarded }}" method="post"><input type="hidden" name="_token" value="{{ token }}"></form>
<twig:CopyButton :value="createdToken" />""",
                },
                "readme": None,
            },
        }
        problems = check_recipe_contracts(failing_kit)
        self.assertTrue(any("_http_action" in p and "uxor_safe_url('same_origin', null)" in p for p in problems))
        self.assertTrue(any("rawAction" in p and "uxor_safe_url('same_origin', null)" in p for p in problems))
        self.assertTrue(any("_unguarded" in p and "enclosing Twig {% if %} guard" in p for p in problems))
        self.assertTrue(any("CopyButton" in p and "createdToken" in p for p in problems))

        passing_kit = {
            "attributes": BASE_ATTRIBUTES,
            "copy-button": base_copy,
            "goodform": {
                "manifest": {
                    "dependencies": {"recipe": ["attributes", "copy-button"], "composer": ["symfony/ux-twig-component:^3.5"]}
                },
                "files": {
                    "templates/components/GoodForm.html.twig": """
{%- set _action = action is not null ? action|uxor_safe_url('same_origin', null) : null -%}
{%- if _action is not null -%}
<form action="{{ _action }}" method="post"><input type="hidden" name="_token" value="{{ token }}"></form>
{%- endif -%}
<form method="get" action="{{ view.path }}"></form>
<twig:CopyButton target="#secret-code" />""",
                },
                "readme": None,
            },
        }
        self.assertEqual(check_recipe_contracts(passing_kit), [])

    def test_requires_twig_extra_bundle_for_html_cva_and_rejects_composer_constraints_excluding_locked(self) -> None:
        kit = {
            "attributes": BASE_ATTRIBUTES,
            "widget": {
                "manifest": {
                    "dependencies": {
                        "recipe": ["attributes"],
                        "composer": [
                            "twig/html-extra:^3.24.0",
                            "symfony/ux-icons:^2.20",
                            "symfony/ux-twig-component:^3.5",
                        ],
                    },
                },
                "files": {
                    "templates/components/Widget.html.twig": """
{%- set s = html_cva(base: 'block') -%}
<div class="{{ s.apply() }}"><twig:ux:icon name="lucide:check" /></div>""",
                },
                "readme": None,
            },
        }
        problems = check_recipe_contracts(kit, locked_composer={"symfony/ux-icons": "3.8.1"})
        self.assertTrue(any('missing direct composer dependency "twig/extra-bundle"' in p for p in problems))
        self.assertTrue(any("symfony/ux-icons:^2.20" in p and "3.8.1" in p for p in problems))
        self.assertIs(satisfies_composer_constraint("3.8.1", "^2.20|^3.0"), True)
        self.assertIs(satisfies_composer_constraint("3.8.1", "^2.20"), False)
        self.assertIs(satisfies_composer_constraint("3.8.1", "^3.5"), True)

    def test_catches_outer_component_props_shadowed_inside_nested_child_blocks_unless_passed_or_aliased(self) -> None:
        child_recipe = {
            "manifest": {"dependencies": {"recipe": ["attributes"], "composer": ["symfony/ux-twig-component:^3.5"]}},
            "files": {
                "templates/components/ConfirmBox.html.twig": (
                    "{%- props confirmLabel = 'Confirm' -%}<div>{% block confirm %}{{ confirmLabel }}{% endblock %}</div>"
                ),
            },
            "readme": None,
        }
        failing_kit = {
            "attributes": BASE_ATTRIBUTES,
            "confirm-box": child_recipe,
            "wrapper": {
                "manifest": {
                    "dependencies": {"recipe": ["attributes", "confirm-box"], "composer": ["symfony/ux-twig-component:^3.5"]}
                },
                "files": {
                    "templates/components/Wrapper.html.twig": """
{%- props confirmLabel = 'Delete permanently' -%}
<twig:ConfirmBox>
    <twig:block name="confirm"><button type="submit">{{ confirmLabel ~ '' }}</button></twig:block>
</twig:ConfirmBox>""",
                },
                "readme": None,
            },
        }
        problems = check_recipe_contracts(failing_kit)
        self.assertTrue(any('outer prop "confirmLabel"' in p and "<twig:ConfirmBox>" in p for p in problems))

        passing_kit = {
            "attributes": BASE_ATTRIBUTES,
            "confirm-box": child_recipe,
            "wrapper": {
                "manifest": {
                    "dependencies": {"recipe": ["attributes", "confirm-box"], "composer": ["symfony/ux-twig-component:^3.5"]}
                },
                "files": {
                    "templates/components/Wrapper.html.twig": """
{%- props confirmLabel = 'Delete permanently' -%}
{%- set _confirm_label = confirmLabel ~ '' -%}
<twig:ConfirmBox :confirmLabel="_confirm_label">
    <twig:block name="confirm"><button type="submit">{{ _confirm_label }}</button></twig:block>
</twig:ConfirmBox>""",
                },
                "readme": None,
            },
        }
        self.assertEqual(check_recipe_contracts(passing_kit), [])

    def test_blocks_ephemeral_or_secret_expressions_inside_aria_live_regions_while_allowing_non_secret_siblings(
        self,
    ) -> None:
        failing_kit = {
            "attributes": BASE_ATTRIBUTES,
            "reveal": {
                "manifest": {"dependencies": {"recipe": ["attributes"], "composer": ["symfony/ux-twig-component:^3.5"]}},
                "files": {
                    "templates/components/Reveal.html.twig": """
<div role="status" data-controller="uxor-ephemeral">
    <code>{{ createdToken ~ '' }}</code>
</div>
<section aria-live="polite">
    <div><code id="s">{{ webhookSecret }}</code></div>
</section>
<twig:Alert variant="success">{{ apiKey }}</twig:Alert>""",
                },
                "readme": None,
            },
        }
        problems = check_recipe_contracts(failing_kit)
        self.assertTrue(any("uxor-ephemeral" in p and "live region" in p for p in problems))
        self.assertTrue(any("webhookSecret" in p and "live region" in p for p in problems))
        self.assertTrue(any("apiKey" in p and "<twig:Alert>" in p for p in problems))

        passing_kit = {
            "attributes": BASE_ATTRIBUTES,
            "reveal": {
                "manifest": {"dependencies": {"recipe": ["attributes"], "composer": ["symfony/ux-twig-component:^3.5"]}},
                "files": {
                    "templates/components/Reveal.html.twig": """
<div role="region" aria-labelledby="t" data-controller="uxor-ephemeral">
    <p id="t" role="status">{{ createdTokenTitle ~ '' }}</p>
    <code>{{ createdToken ~ '' }}</code>
</div>""",
                },
                "readme": None,
            },
        }
        self.assertEqual(check_recipe_contracts(passing_kit), [])

    def test_blocks_capability_style_urls_and_secrets_in_copy_button_literal_values(self) -> None:
        base_copy = {
            "manifest": {"dependencies": {"recipe": ["attributes"], "composer": ["symfony/ux-twig-component:^3.5"]}},
            "files": {
                "templates/components/CopyButton.html.twig": "{%- props value = null, target = null -%}<span></span>",
            },
            "readme": "\n".join(
                [
                    "```twig",
                    '<twig:CopyButton value="https://example.com/invite/abc123" />',
                    '<twig:CopyButton value="https://example.com/reset-password?token=xyz" />',
                    '<twig:CopyButton value="https://example.com/download?sig=deadbeef" />',
                    '<twig:CopyButton value="https://example.com/docs/getting-started" />',
                    "```",
                ]
            ),
        }
        problems = check_recipe_contracts({"attributes": BASE_ATTRIBUTES, "copy-button": base_copy})
        self.assertEqual(len(problems), 3)
        self.assertTrue(all("README.md#fence-1" in p and "CopyButton" in p for p in problems))

    def test_blocks_dynamic_query_selector_in_recipe_stimulus_controllers(self) -> None:
        failing_kit = {
            "attributes": BASE_ATTRIBUTES,
            "copier": {
                "manifest": {"dependencies": {"recipe": [], "composer": []}},
                "files": {
                    "assets/controllers/uxor_copier_controller.js": """
export default class {
    resolve() {
        return document.querySelector(this.targetValue);
    }
}""",
                },
                "readme": None,
            },
        }
        problems = check_recipe_contracts(failing_kit)
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], r"uxor_copier_controller\.js.*querySelector\(this\.targetValue\)")

        passing_kit = {
            "attributes": BASE_ATTRIBUTES,
            "copier": {
                "manifest": {"dependencies": {"recipe": [], "composer": []}},
                "files": {
                    "assets/controllers/uxor_copier_controller.js": """
export default class {
    resolve() {
        const matches = this.element.getRootNode().querySelectorAll(this.targetValue);
        return 1 === matches.length ? matches[0] : null;
    }
}""",
                },
                "readme": None,
            },
        }
        self.assertEqual(check_recipe_contracts(passing_kit), [])

    def test_rejects_undeclared_cross_recipe_controller_template_and_php_namespace_refs(self) -> None:
        kit = {
            "attributes": BASE_ATTRIBUTES,
            "turbo": {
                "manifest": {"dependencies": {"recipe": [], "composer": []}},
                "files": {
                    "assets/controllers/uxor_change_cue_controller.js": "export default class {}\n",
                },
                "readme": None,
            },
            "layouts": {
                "manifest": {"dependencies": {"recipe": [], "composer": []}},
                "files": {
                    "templates/layouts/base.html.twig": "<html>{% block body %}{% endblock %}</html>\n",
                },
                "readme": None,
            },
            "shared-php": {
                "manifest": {"dependencies": {"recipe": [], "composer": []}},
                "files": {
                    "src/Shared/Helper.php": "<?php\nnamespace App\\UXor\\Shared;\nfinal class Helper {}\n",
                },
                "readme": None,
            },
            "consumer": {
                "manifest": {"dependencies": {"recipe": [], "composer": ["symfony/ux-twig-component"]}},
                "files": {
                    "templates/components/Consumer.html.twig": (
                        "{% extends 'layouts/base.html.twig' %}\n"
                        '<div data-controller="uxor-change-cue"></div>\n'
                    ),
                    "src/Consumer/UseHelper.php": (
                        "<?php\nnamespace App\\UXor\\Consumer;\n"
                        "use App\\UXor\\Shared\\Helper;\nfinal class UseHelper {}\n"
                    ),
                },
                "readme": None,
            },
        }
        problems = check_recipe_contracts(kit)
        self.assertIn('consumer/manifest.json: missing direct recipe dependency "layouts"', problems)
        self.assertIn('consumer/manifest.json: missing direct recipe dependency "turbo"', problems)
        self.assertIn('consumer/manifest.json: missing direct recipe dependency "shared-php"', problems)

    def test_the_real_kit_passes_all_recipe_contract_checks(self) -> None:
        kit = load_kit_contracts(REPO_ROOT)
        self.assertEqual(check_recipe_contracts(kit, locked_composer=load_locked_composer_versions(REPO_ROOT)), [])


if __name__ == "__main__":
    unittest.main()
