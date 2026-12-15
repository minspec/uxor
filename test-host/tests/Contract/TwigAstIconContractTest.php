<?php

declare(strict_types=1);

namespace App\Tests\Contract;

use App\Tests\Contract\Support\ContractAnalyzerTestCase;
use PHPUnit\Framework\Attributes\DataProvider;

/**
 * Verifies every recipe icon call resolves statically to full `lucide:*` names via real Twig ASTs.
 */
final class TwigAstIconContractTest extends ContractAnalyzerTestCase
{
    public function testEveryRecipeIconResolvesStaticallyToLucideViaTwigAst(): void
    {
        $analyzer = $this->analyzer();
        $templates = $this->recipeTemplates();

        $checkedIcons = 0;
        $problems = [];
        foreach ($templates as $relPath => $source) {
            $ast = $analyzer->parse($source, $relPath);
            $audit = $analyzer->auditIcons($ast, $relPath);
            $checkedIcons += $audit['checked'];
            array_push($problems, ...$audit['problems']);
        }

        self::assertGreaterThanOrEqual(70, $checkedIcons, 'Expected to audit all shipped recipe icon usages.');
        self::assertSame([], $problems, implode("\n", $problems));
    }

    #[DataProvider('unsafeIconFixtures')]
    public function testIconAstValidatorRejectsNonLucideOrDynamicIcons(string $template, string $expectedMessageFragment): void
    {
        $analyzer = $this->analyzer();
        $ast = $analyzer->parse($template, 'icon-fixture.html.twig');
        $audit = $analyzer->auditIcons($ast, 'icon-fixture.html.twig');

        self::assertGreaterThan(0, $audit['checked'], 'Expected AST icon audit to inspect at least one icon.');
        self::assertNotSame([], $audit['problems'], 'Expected AST icon validator to reject defective icon fixture.');
        self::assertStringContainsString($expectedMessageFragment, implode("\n", $audit['problems']));
    }

    /**
     * @return iterable<string, array{string, string}>
     */
    public static function unsafeIconFixtures(): iterable
    {
        yield 'Elvis shorthand ux_icon with non-lucide truthy operand' => [
            "{{ ux_icon('tabler:search' ?: 'lucide:check') }}",
            'tabler:search',
        ];

        yield 'Elvis shorthand bound prop on twig:ux:icon with non-lucide truthy operand' => [
            "<twig:ux:icon :name=\"'tabler:search' ?: 'lucide:check'\" />",
            'tabler:search',
        ];

        yield 'Elvis shorthand interpolated prop on twig:ux:icon with non-lucide truthy operand' => [
            '<twig:ux:icon name="{{ \'tabler:search\' ?: \'lucide:check\' }}" />',
            'tabler:search',
        ];

        yield 'Elvis shorthand ux_icon with non-lucide fallback operand' => [
            "{{ ux_icon('lucide:check' ?: 'tabler:search') }}",
            'tabler:search',
        ];

        yield 'ternary with non-lucide false branch' => [
            "{{ ux_icon(active ? 'lucide:check' : 'heroicons:x') }}",
            'heroicons:x',
        ];

        yield 'nested Elvis inside ternary branch' => [
            "{{ ux_icon(active ? 'lucide:check' : ('tabler:skull' ?: 'lucide:x')) }}",
            'tabler:skull',
        ];

        yield 'concatenated icon name built from parts' => [
            "{{ ux_icon('lucide:' ~ name) }}",
            'built from parts',
        ];

        yield 'interpolated icon name built from parts on twig:ux:icon' => [
            '<twig:ux:icon name="lucide:{{ name }}" />',
            'built from parts',
        ];

        yield 'mutating filter on icon name' => [
            "{{ ux_icon('lucide:check'|upper) }}",
            'changed by filter',
        ];

        yield 'if-branch overwriting icon variable with non-lucide icon' => [
            <<<'TWIG'
            {%- set _icon = 'lucide:check' -%}
            {%- if failed -%}
                {%- set _icon = 'tabler:alert-triangle' -%}
            {%- endif -%}
            {{ ux_icon(_icon) }}
            TWIG,
            'tabler:alert-triangle',
        ];

        yield 'lookup map containing a non-lucide icon value' => [
            '<twig:ux:icon name="{{ {ok: \'lucide:check\', bad: \'tabler:x\'}[state] }}" />',
            'tabler:x',
        ];

        yield 'unbound variable icon name' => [
            '{{ ux_icon(iconName) }}',
            'unbound variable',
        ];

        yield 'twig:ux:icon without a name attribute' => [
            '<twig:ux:icon class="size-4" />',
            'icon without a name',
        ];

        yield 'variable-driven component(icon_cmp) holding ux:icon with non-lucide icon is rejected' => [
            "{%- set icon_cmp = 'ux:icon' -%}{{ component(icon_cmp, {name: 'tabler:skull'}) }}",
            'tabler:skull',
        ];

        yield 'conditional branch variable component(icon_cmp) holding ux:icon with non-lucide icon is rejected' => [
            "{%- set icon_cmp = flag ? 'ux:icon' : 'Button' -%}{{ component(icon_cmp, {name: 'tabler:skull'}) }}",
            'tabler:skull',
        ];

        yield 'unresolved dynamic component(unknown_var) fails closed in icon audit' => [
            '{{ component(unknown_var) }}',
            'unbound variable "unknown_var"',
        ];
    }

    #[DataProvider('safeIconFixtures')]
    public function testIconAstValidatorAcceptsValidLucideIconsAndIgnoresCommentsAndStrings(string $template, int $expectedChecked): void
    {
        $analyzer = $this->analyzer();
        $ast = $analyzer->parse($template, 'icon-safe.html.twig');
        $audit = $analyzer->auditIcons($ast, 'icon-safe.html.twig');

        self::assertSame($expectedChecked, $audit['checked']);
        self::assertSame([], $audit['problems'], implode("\n", $audit['problems']));
    }

    /**
     * @return iterable<string, array{string, int}>
     */
    public static function safeIconFixtures(): iterable
    {
        yield 'ternary choosing between two lucide icons' => [
            "{{ ux_icon(active ? 'lucide:check' : 'lucide:x') }}",
            1,
        ];

        yield 'Elvis choosing between two lucide icons' => [
            "{{ ux_icon('lucide:check' ?: 'lucide:x') }}",
            1,
        ];

        yield 'ternary comparing non-lucide string in condition only' => [
            '<twig:ux:icon name="{{ _variant == \'danger\' ? \'lucide:circle-alert\' : \'lucide:info\' }}" />',
            1,
        ];

        yield 'guarded variable resolved from local lucide lookup map with null fallback' => [
            <<<'TWIG'
            {%- set _icons = {right: 'lucide:chevron-right', bottom: 'lucide:chevron-down'} -%}
            {%- set _icon = _icons[dir] ?? null -%}
            {%- if _icon -%}
                <twig:ux:icon :name="_icon" />
            {%- endif -%}
            TWIG,
            1,
        ];

        yield 'commented-out and string-literal non-lucide icons are ignored by real Twig lexer' => [
            <<<'TWIG'
            {# <form method="post" action="/evil"></form> {{ ux_icon('tabler:skull') }} <twig:ux:icon name="heroicons:fire" /> {{ html_cva() }} #}
            <p>{{ "ux_icon('tabler:skull') <twig:ux:icon name='heroicons:fire' />" }}</p>
            TWIG,
            0,
        ];

        yield 'variable-driven component(icon_cmp) holding ux:icon with valid lucide icon is accepted' => [
            "{%- set icon_cmp = 'ux:icon' -%}{{ component(icon_cmp, {name: 'lucide:check'}) }}",
            1,
        ];

        yield 'variable-driven non-icon component(cmp) is accepted by icon audit' => [
            "{%- set cmp = 'Button' -%}{{ component(cmp) }}",
            0,
        ];
    }
}
