<?php

declare(strict_types=1);

namespace App\Command;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Renders handler, attribute, calendar, editor, markdown, chart, and sidebar cases for HostilePropsCommand.
 */
#[Exclude]
final class HostilePropsComponentBuilder
{
    public function __construct(
        private readonly HostilePropsTemplateRenderer $renderer,
    ) {
    }

    /** @return list<string> */
    public function missingActionComponents(): array
    {
        $covered = array_flip(array_column(HostilePropsCatalog::ACTION_PROPS, 0));
        $missing = [];
        foreach ($this->renderer->componentTemplates() as $component => $source) {
            if (1 === preg_match('/<form\b[^>]*\bmethod\s*=\s*["\']post["\']/i', $source) && !isset($covered[$component])) {
                $missing[] = $component;
            }
        }
        sort($missing);

        return $missing;
    }

    /**
     * @return array{cases: list<array{component: string, set: int, bag: bool, html: string}>, legit: list<array{component: string, expected: array<string, string>, html: string}>}
     */
    public function handlers(): array
    {
        $templates = array_keys(array_filter(
            $this->renderer->componentTemplates(),
            static fn (string $source): bool => str_contains($source, 'attributes'),
        ));
        sort($templates);

        $cases = [];
        foreach ($templates as $component) {
            [$markup, $recipe] = HostilePropsCatalog::HANDLER_MARKUP[$component] ?? ['<twig:%1$s %2$s>Text</twig:%1$s>', null];
            foreach ([[], ...HostilePropsCatalog::URL_ATTRIBUTE_SETS] as $set => $urls) {
                $cases[] = [
                    'component' => $component,
                    'set' => $set,
                    'bag' => !\in_array($component, ['Drawer:Content', 'Modal:Content'], true),
                    'html' => $this->renderer->render(
                        \sprintf($markup, $component, '{{ ...handlers }}'),
                        ['handlers' => HostilePropsCatalog::HANDLERS + $urls] + $this->renderer->contextFor($recipe),
                    ),
                ];
            }
        }

        $legit = [];
        foreach (HostilePropsCatalog::LEGIT_MARKUP as $component => $markup) {
            $expected = match ($component) {
                'Pagination:Link' => array_diff_key(HostilePropsCatalog::LEGIT, ['class' => true]),
                'Avatar:GroupCount' => HostilePropsCatalog::LEGIT + ['href' => '/x', 'formaction' => '/f'],
                default => HostilePropsCatalog::LEGIT,
            };
            $legit[] = [
                'component' => $component,
                'expected' => $expected,
                'html' => $this->renderer->render($markup, ['handlers' => HostilePropsCatalog::HANDLERS + HostilePropsCatalog::LEGIT]),
            ];
        }

        return ['cases' => $cases, 'legit' => $legit];
    }

    /** @return array{expected: array<string, string>, absent: list<string>, html: string} */
    public function attributes(): array
    {
        return [
            'expected' => ['data-test' => 'ok', 'title' => 'Hint', '@click' => 'go', 'x-on:click.prevent' => 'go', 'data-flag' => ''],
            'absent' => ['hidden', 'autofocus', 'tabindex'],
            'html' => $this->renderer->render(
                '<twig:FormField for="field" label="Label" help="Help" :labelAttr="value" :helpAttr="value"><input id="field"></twig:FormField>',
                ['value' => HostilePropsCatalog::LABEL_ATTRIBUTES],
            ),
        ];
    }

    /** @return array{html: string} */
    public function calendar(): array
    {
        $hostile = ['2026-13-45', '2026-02-30', '2026-3-12', 'x onmouseover=window.__xss=1', '"><svg onload=window.__xss=1>', '2026-03-12'];
        $names = array_keys(HostilePropsCatalog::LABEL_ATTRIBUTES);

        return ['html' => $this->renderer->render(HostilePropsCatalog::CALENDAR, [
            'selected' => $hostile,
            'month' => '"><svg onload=window.__xss=1>',
            'modifiers' => array_fill_keys($names, ['2026-03-12']) + ['booked' => ['2026-03-12', '2026-13-45']],
            'inputAttr' => HostilePropsCatalog::LABEL_ATTRIBUTES + ['form' => 'booking', 'type' => 'text', 'name' => 'evil', 'value' => 'evil', 'onchange' => 'window.__xss=1', 'OnInput' => 'window.__xss=1'],
        ])];
    }

    /** @return array{html: string} */
    public function editor(): array
    {
        $value = '<p style="color:red" class="x" id="y" data-controller="z" onmouseover="x()">attributes</p><script>x()</script><style>p{}</style><img src=x onerror=x()><svg onload=x()></svg><math><mi>x</mi></math><iframe src="/"></iframe><form><input></form>'
            .'<p><a href="javascript:alert(1)">js</a><a href=" jav&#x09;ascript:alert(1)">js2</a><a href="data:text/html,x">data</a><a href="vbscript:x">vb</a><a href="https://example.com" target="_blank" rel="opener" onclick="x()">target</a></p>';

        return [
            'html' => $this->renderer->render('<twig:Editor id="hostile-editor" name="body" label="Body" :value="value" data-testid="editor" />', ['value' => $value]),
        ];
    }

    /** @return array{html: string} */
    public function markdown(): array
    {
        return [
            'html' => $this->renderer->render('<twig:MarkdownEditor id="hostile-markdown" name="body" label="Body" :value="value" data-testid="markdown" />', ['value' => '</textarea><script>window.__xss=1</script><img src=x onerror="window.__xss=1">']),
        ];
    }

    /** @return array{html: string} */
    public function chart(): array
    {
        return ['html' => $this->renderer->render(HostilePropsCatalog::CHART, [
            'id' => 'c" onmouseover="window.__xss=1',
            'title' => '"><svg onload=window.__xss=1>',
            'type' => 'bar onclick=x',
            'size' => '"><script>window.__xss=1</script>',
            'table' => 'visible" onfocus="window.__xss=1',
            'labels' => ['<img src=x onerror=window.__xss=1>', 'B'],
            'datasets' => [['label' => '"><svg onload=window.__xss=1>', 'data' => ['<script>window.__xss=1</script>', 2]]],
        ])];
    }

    /** @return array{path: string, html: string} */
    public function sidebar(): array
    {
        return [
            'path' => HostilePropsCatalog::SIDEBAR_PATH,
            'html' => $this->renderer->render(HostilePropsCatalog::SIDEBAR, [
                'rejected' => 'javascript:alert(document.domain)',
                'current' => HostilePropsCatalog::SIDEBAR_PATH,
            ]),
        ];
    }
}
