<?php

declare(strict_types=1);

namespace App\Tests\Contract;

use App\Tests\Contract\Support\ContractAnalyzerTestCase;
use PHPUnit\Framework\Attributes\DataProvider;

/**
 * Verifies every POST-capable form, submit control, CSRF input, and raw HTML output across recipe
 * templates via real parsed Twig ASTs.
 */
final class TwigAstPostFormContractTest extends ContractAnalyzerTestCase
{
    public function testEveryRecipePostFormIsSanitizedAndEnclosedInASoundIfNodeGuard(): void
    {
        $analyzer = $this->analyzer();
        $templates = $this->recipeTemplates();
        self::assertGreaterThan(100, \count($templates), 'Expected to discover recipe Twig templates.');

        $checkedPostForms = 0;
        $problems = [];
        foreach ($templates as $relPath => $source) {
            $ast = $analyzer->parse($source, $relPath);
            $audit = $analyzer->auditPostForms($ast, $relPath);
            $checkedPostForms += $audit['checked'];
            foreach ($audit['problems'] as $problem) {
                $problems[] = $problem;
            }
        }

        self::assertGreaterThanOrEqual(13, $checkedPostForms, 'Expected to audit all shipped recipe POST <form> elements.');
        self::assertSame([], $problems, implode("\n", $problems));
    }

    public function testAQuotedGreaterThanAcrossTwigNodesKeepsTheStartTagOpen(): void
    {
        $analyzer = $this->analyzer();
        $source = <<<'TWIG'
            <form title='before {{ label }} > after' {% if post %}method="post"{% endif %} action="{{ target }}"></form>
            <form title="before {{ label }} > after" method="post" action="{{ path('save') }}"></form>
            TWIG;
        $ast = $analyzer->parse($source, 'quotes.twig');

        $audit = $analyzer->auditPostForms($ast, 'quotes.twig');

        self::assertSame(2, $audit['checked']);
        self::assertCount(1, $audit['problems']);
        self::assertStringContainsString('quotes.twig:1: POST <form> action must be sanitized', $audit['problems'][0]);
    }

    public function testClosingAQuotedTagInOneRawBranchLeavesItsSiblingOpen(): void
    {
        $analyzer = $this->analyzer();
        $source = <<<'TWIG'
            <form title="{{ (ok ? 'a">' : 'b>')|raw }}" method="post" action="{{ target }}"></form>
            TWIG;
        $ast = $analyzer->parse($source, 'split.twig');

        $audit = $analyzer->auditPostForms($ast, 'split.twig');

        self::assertSame(1, $audit['checked']);
        self::assertCount(3, $audit['problems']);
        self::assertStringContainsString('unclosed/split <form>', $audit['problems'][0]);
        self::assertStringContainsString('inconsistent <form> nesting', $audit['problems'][1]);
        self::assertStringContainsString('POST <form> action must be sanitized', $audit['problems'][2]);
    }

    public function testAnUnfinishedTagCannotEscapeIntoAnotherTemplateOrBlockVisit(): void
    {
        $analyzer = $this->analyzer();
        $partial = $analyzer->parse('<form title="open {{ label }}', 'partial.twig');
        $source = <<<'TWIG'
            {% block example %}
                <form method="get"><form title="{{ value }} >" method="post" action="{{ target }}"></form></form>
            {% endblock %}
            {{ block('example') }}
            TWIG;
        $ast = $analyzer->parse($source, 'nested.twig');

        $audit = $analyzer->auditPostForms($ast, 'nested.twig');
        self::assertSame(2, $audit['checked']);
        self::assertCount(2, $audit['problems']);
        self::assertSame($audit['problems'][0], $audit['problems'][1]);
        self::assertStringContainsString('nested.twig:2: POST <form> action must be sanitized', $audit['problems'][0]);

        $analyzer->auditPostForms($partial, 'partial.twig');
        self::assertSame($audit, $analyzer->auditPostForms($ast, 'nested.twig'));
    }

    #[DataProvider('unsafePostFormFixtures')]
    public function testPostFormAstValidatorRejectsUnsafeOrUnguardedForms(string $template, string $expectedMessageFragment): void
    {
        $analyzer = $this->analyzer();
        $ast = $analyzer->parse($template, 'fixture.html.twig');
        $problems = $analyzer->postFormProblems($ast, 'fixture.html.twig');

        self::assertNotSame([], $problems, 'Expected AST validator to reject unsafe POST form fixture.');
        self::assertStringContainsString($expectedMessageFragment, implode("\n", $problems));
    }

    /**
     * @return iterable<string, array{string, string}>
     */
    public static function unsafePostFormFixtures(): iterable
    {
        yield 'unconditional sanitized action' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            <form method="post" action="{{ _action }}">
                <input type="hidden" name="_token" value="{{ token }}">
            </form>
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'inside falsy else branch of positive if' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- if _action -%}
                <p>Disabled</p>
            {%- else -%}
                <form method="post" action="{{ _action }}">
                    <input type="hidden" name="_token" value="{{ token }}">
                </form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'inside negated if branch' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- if not _action -%}
                <form method="post" action="{{ _action }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'inside disjunctive if allowing null action' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- if _action or fallbackFlag -%}
                <form method="post" action="{{ _action }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'inside truthy branch of disabled flag (wrong polarity)' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- set _disabled = readOnly or _action is null -%}
            {%- if _disabled -%}
                <form method="post" action="{{ _action }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'after closed endif' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- if _action -%}
                <p>Ready</p>
            {%- endif -%}
            <form method="post" action="{{ _action }}"></form>
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'guarded only by is defined (null is still defined)' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- if _action is defined -%}
                <form method="post" action="{{ _action }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'unsanitized action prop even inside if' => [
            <<<'TWIG'
            {%- if action -%}
                <form method="post" action="{{ action }}"></form>
            {%- endif -%}
            TWIG,
            'uxor_safe_url',
        ];

        yield 'inline uxor_safe_url guarded only by unsanitized raw prop' => [
            <<<'TWIG'
            {%- if action -%}
                <form method="post" action="{{ action|uxor_safe_url('same_origin', null) }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'hardcoded literal action' => [
            <<<'TWIG'
            <form method="post" action="/hardcoded"></form>
            TWIG,
            'single Twig expression',
        ];

        yield 'unguarded POST form inside embedded component block' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            <twig:Card>
                <form method="post" action="{{ _action }}"></form>
            </twig:Card>
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'guarded only by is not same as(false) (null satisfies null !== false)' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction is not same as(false) -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'guarded only by is not same as empty string (null satisfies null !== "")' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction is not same as('') -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'guarded only by strict !== false (null satisfies null !== false)' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction !== false -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'guarded only by strict !== empty string (null satisfies null !== "")' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction !== '' -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'else branch of strict is same as(false) still permits null' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction is same as(false) -%}
                <p>Disabled</p>
            {%- else -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'strict equality with empty string does not guard a non-empty action' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction is same as('') -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'strict equality with false does not guard a non-empty action' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction === false -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'strict equality with null proves null rather than non-null' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction === null -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'inline uxor_safe_url guarded only by is not same as(false)' => [
            <<<'TWIG'
            {%- if action|uxor_safe_url('same_origin', null) is not same as(false) -%}
                <form method="post" action="{{ action|uxor_safe_url('same_origin', null) }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'direct reassignment of guarded action inside if invalidates guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- if a -%}
                {%- set a = url2|uxor_safe_url('same_origin', null) -%}
                <form method="post" action="{{ a }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'reassignment of variable underlying derived guard inside if invalidates guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- set ok = a is not null -%}
            {%- if ok -%}
                {%- set a = url2|uxor_safe_url('same_origin', null) -%}
                <form method="post" action="{{ a }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'reassignment of variable after derived guard is computed invalidates guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- set ok = a is not null -%}
            {%- set a = url2|uxor_safe_url('same_origin', null) -%}
            {%- if ok -%}
                <form method="post" action="{{ a }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'reassignment of derived guard variable before if invalidates guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- set ok = a is not null -%}
            {%- set ok = otherFlag -%}
            {%- if ok -%}
                <form method="post" action="{{ a }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'retroactive reassignment of guard variable inside if does not prove action' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- set ok = otherFlag -%}
            {%- if ok -%}
                {%- set ok = a is not null -%}
                <form method="post" action="{{ a }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'conditional reassignment inside nested if invalidates outer guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- if a -%}
                {%- if override -%}
                    {%- set a = url2|uxor_safe_url('same_origin', null) -%}
                {%- endif -%}
                <form method="post" action="{{ a }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'capture set reassignment inside guard invalidates sanitization and guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- if a -%}
                {%- set a -%}{{ url2 }}{%- endset -%}
                <form method="post" action="{{ a }}"></form>
            {%- endif -%}
            TWIG,
            'uxor_safe_url',
        ];

        yield 'reassignment of input variable invalidates inline uxor_safe_url guard' => [
            <<<'TWIG'
            {%- if action|uxor_safe_url('same_origin', null) -%}
                {%- set action = otherAction -%}
                <form method="post" action="{{ action|uxor_safe_url('same_origin', null) }}"></form>
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'with block shadowing guarded variable invalidates guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- if a -%}
                {%- with { a: url2|uxor_safe_url('same_origin', null) } -%}
                    <form method="post" action="{{ a }}"></form>
                {%- endwith -%}
            {%- endif -%}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'dynamic form method expression requires full POST action proof' => [
            <<<'TWIG'
            <form method="{{ value }}" action="{{ raw }}"></form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'conditional Twig branch emitting method="post" inside form tag requires full POST action proof' => [
            <<<'TWIG'
            <form {% if isPost %}method="post"{% endif %} action="{{ raw }}"></form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'conditional Twig branch inside quoted method attribute requires full POST action proof' => [
            <<<'TWIG'
            <form method="{% if isPost %}post{% else %}get{% endif %}" action="{{ raw }}"></form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'dynamic attribute expression inside form tag requires full POST action proof' => [
            <<<'TWIG'
            <form {{ extraAttr }} action="{{ raw }}"></form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'HTML-entity-encoded form method="p&#111;st" requires full POST action proof' => [
            <<<'TWIG'
            <form method="p&#111;st" action="{{ raw }}"></form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'button with formmethod="post" and unsafe formaction inside GET form is rejected' => [
            <<<'TWIG'
            <form method="get" action="{{ view.path }}">
                <button type="submit" formmethod="post" formaction="{{ raw }}">Submit</button>
            </form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'button with entity-encoded formmethod="p&#111;st" and unguarded sanitized formaction is rejected' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            <form method="get" action="{{ view.path }}">
                <button type="submit" formmethod="p&#111;st" formaction="{{ _action }}">Submit</button>
            </form>
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'button with conditional formmethod="post" and unsafe formaction is rejected' => [
            <<<'TWIG'
            <form method="get" action="{{ view.path }}">
                <button type="submit" {% if isPost %}formmethod="post"{% endif %} formaction="{{ raw }}">Submit</button>
            </form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'button with unsafe formaction overriding a safe POST form is rejected' => [
            <<<'TWIG'
            <form method="post" action="{{ path('app_save') }}">
                <button type="submit" formaction="{{ raw }}">Override</button>
            </form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'input submit with formmethod="post" inside GET form with raw action is rejected' => [
            <<<'TWIG'
            <form method="get" action="{{ raw }}">
                <input type="submit" formmethod="post">
            </form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'input submit with dynamic formmethod without formaction inside GET form with raw action is rejected' => [
            <<<'TWIG'
            <form method="get" action="{{ raw }}">
                <input type="submit" formmethod="{{ methodOverride }}">
            </form>
            TWIG,
            'uxor_safe_url',
        ];

        yield 'button with POST formmethod without formaction outside any form is rejected' => [
            <<<'TWIG'
            <button type="submit" formmethod="post">Orphan</button>
            TWIG,
            'inside a provably safe <form>',
        ];

        yield 'if-branch overwriting sanitized action with unsanitized action before POST form is rejected' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- if override -%}
                {%- set _action = rawAction -%}
            {%- endif -%}
            {%- if _action -%}
                <form method="post" action="{{ _action }}">
                    <input type="hidden" name="_token" value="{{ token }}">
                </form>
            {%- endif -%}
            TWIG,
            'uxor_safe_url',
        ];

        yield 'if-else assigning sanitized action in one branch and unsanitized action in else branch is rejected' => [
            <<<'TWIG'
            {%- if flag -%}
                {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- else -%}
                {%- set _action = rawAction -%}
            {%- endif -%}
            {%- if _action -%}
                <form method="post" action="{{ _action }}"></form>
            {%- endif -%}
            TWIG,
            'uxor_safe_url',
        ];

        yield 'elvis action expression allowing unsanitized fallback is rejected' => [
            <<<'TWIG'
            {%- set _action = rawAction ?: action|uxor_safe_url('same_origin', null) -%}
            {%- if _action -%}
                <form method="post" action="{{ _action }}"></form>
            {%- endif -%}
            TWIG,
            'uxor_safe_url',
        ];

        yield 'POST form literal emitted through |raw without same-origin guard is rejected' => [
            <<<'TWIG'
            {{ '<form method="post" action="/evil"><input type="hidden" name="_token" value="t"></form>'|raw }}
            TWIG,
            'single Twig expression',
        ];

        yield 'POST form with unsanitized action concatenated into |raw output is rejected' => [
            <<<'TWIG'
            {{ ('<form method="post" action="' ~ action ~ '"></form>')|raw }}
            TWIG,
            'uxor_safe_url',
        ];

        yield 'POST form with unsanitized interpolated action inside |raw output is rejected' => [
            <<<'TWIG'
            {{ "<form method=\"post\" action=\"#{action}\"></form>"|raw }}
            TWIG,
            'uxor_safe_url',
        ];

        yield 'POST form with sanitized action emitted via |raw without enclosing IfNode guard is rejected' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {{ ('<form method="post" action="' ~ _action ~ '"><input type="hidden" name="_token" value="' ~ token ~ '"></form>')|raw }}
            TWIG,
            'enclosing Twig IfNode branch',
        ];

        yield 'POST form stored in variable and emitted via |raw is rejected' => [
            <<<'TWIG'
            {%- set rawForm = '<form method="post" action="' ~ action ~ '"></form>' -%}
            {{ rawForm|raw }}
            TWIG,
            'uxor_safe_url',
        ];

        yield 'conditional if-branch variable emitting POST form via |raw is rejected' => [
            <<<'TWIG'
            {%- set html = '<p>Safe</p>' -%}
            {%- if evil -%}
                {%- set html = '<form method="post" action="/evil"></form>' -%}
            {%- endif -%}
            {{ html|raw }}
            TWIG,
            'single Twig expression',
        ];

        yield 'POST form emitted through Elvis |raw expression is rejected' => [
            <<<'TWIG'
            {{ ('<form method="post" action="/evil"></form>' ?: '')|raw }}
            TWIG,
            'single Twig expression',
        ];

        yield 'POST form split across |raw fragments and unguarded action print is rejected' => [
            <<<'TWIG'
            {{ '<form method="post" action="'|raw }}{{ action }}{{ '"></form>'|raw }}
            TWIG,
            'uxor_safe_url',
        ];

        yield 'POST form emitted inside autoescape false block is rejected' => [
            <<<'TWIG'
            {%- autoescape false -%}
                {{ '<form method="post" action="/evil"></form>' }}
            {%- endautoescape -%}
            TWIG,
            'single Twig expression',
        ];

        yield 'POST form constant string print (which Twig emits unescaped) is rejected' => [
            <<<'TWIG'
            {{ '<form method="post" action="/evil"></form>' }}
            TWIG,
            'single Twig expression',
        ];

        yield 'CSRF token input rendered outside guarded POST form and IfNode is rejected' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            <input type="hidden" name="_token" value="{{ token }}">
            {%- if _action -%}
                <form method="post" action="{{ _action }}"></form>
            {%- endif -%}
            TWIG,
            'CSRF token <input>',
        ];

        yield 'CSRF token input emitted after closing IfNode that opened POST form is rejected' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- if _action -%}
                <form method="post" action="{{ _action }}">
            {%- endif -%}
            <input type="hidden" name="_token" value="{{ token }}">
            {%- if _action -%}
                </form>
            {%- endif -%}
            TWIG,
            'CSRF token <input>',
        ];

        yield 'CSRF token input inside GET form is rejected' => [
            <<<'TWIG'
            <form method="get" action="{{ view.path }}">
                <input type="hidden" name="_csrf_token" value="{{ csrf_token('logout') }}">
            </form>
            TWIG,
            'CSRF token <input>',
        ];

        yield 'CSRF token input emitted via |raw outside guarded POST form is rejected' => [
            <<<'TWIG'
            {{ '<input type="hidden" name="_token" value="secret">'|raw }}
            TWIG,
            'CSRF token <input>',
        ];

        yield 'conditional ternary split |raw POST form fragment fails closed' => [
            <<<'TWIG'
            {{ (enabled ? '<form method="post" action="' : '')|raw }}{{ action }}{{ (enabled ? '"></form>' : '')|raw }}
            TWIG,
            'unclosed/split <form> tag',
        ];

        yield 'ternary with |raw inside arm splitting POST form fragment fails closed' => [
            <<<'TWIG'
            {{ enabled ? '<form method="post" action="'|raw : '' }}{{ action }}{{ enabled ? '"></form>'|raw : '' }}
            TWIG,
            'unclosed/split <form> tag',
        ];

        yield 'Elvis split |raw POST form fragment fails closed' => [
            <<<'TWIG'
            {{ (prefix ?: '<form method="post" action="')|raw }}{{ action }}{{ (suffix ?: '"></form>')|raw }}
            TWIG,
            'unclosed/split <form> tag',
        ];

        yield 'null-coalescing split |raw POST form fragment fails closed' => [
            <<<'TWIG'
            {{ (prefix ?? '<form method="post" action="')|raw }}{{ action }}{{ (suffix ?? '"></form>')|raw }}
            TWIG,
            'unclosed/split <form> tag',
        ];

        yield 'null-coalescing with |raw inside right arm splitting POST form fragment fails closed' => [
            <<<'TWIG'
            {{ prefix ?? '<form method="post" action="'|raw }}{{ action }}{{ suffix ?? '"></form>'|raw }}
            TWIG,
            'unclosed/split <form> tag',
        ];

        yield 'conditional |raw fragment opening a <form> on only one branch fails closed' => [
            <<<'TWIG'
            {{ (enabled ? '<form method="post" action="' ~ path('app_ok') ~ '">' : '')|raw }}
            TWIG,
            'inconsistent <form> nesting state',
        ];

        yield '17-entry lookup map feeding |raw overflows branch budget and fails closed' => [
            <<<'TWIG'
            {%- set _map = {
                k1: '<p>1</p>', k2: '<p>2</p>', k3: '<p>3</p>', k4: '<p>4</p>',
                k5: '<p>5</p>', k6: '<p>6</p>', k7: '<p>7</p>', k8: '<p>8</p>',
                k9: '<p>9</p>', k10: '<p>10</p>', k11: '<p>11</p>', k12: '<p>12</p>',
                k13: '<p>13</p>', k14: '<p>14</p>', k15: '<p>15</p>', k16: '<p>16</p>',
                k17: '<form method="post" action="/evil"></form>'
            } -%}
            {{ _map[key]|raw }}
            TWIG,
            'branch expansion budget',
        ];

        yield 'Cartesian-product 5x5 overflow feeding |raw fails closed' => [
            <<<'TWIG'
            {%- set _left = {
                a1: '<p>', a2: '<div>', a3: '<span>', a4: '<section>',
                a5: '<form method="post" action="/evil">'
            } -%}
            {%- set _right = {
                b1: '</p>', b2: '</div>', b3: '</span>', b4: '</section>',
                b5: '</form>'
            } -%}
            {{ (_left[k1] ~ _right[k2])|raw }}
            TWIG,
            'branch expansion budget',
        ];

        yield '|format filter injecting POST form via format argument into |raw is rejected' => [
            <<<'TWIG'
            {{ '%s'|format('<form method="post" action="/evil"></form>')|raw }}
            TWIG,
            'single Twig expression',
        ];

        yield '|format filter injecting unsanitized action into POST form |raw is rejected' => [
            <<<'TWIG'
            {{ '<form method="post" action="%s"></form>'|format(action)|raw }}
            TWIG,
            'uxor_safe_url',
        ];

        yield '|replace filter injecting POST form via replacement map value into |raw is rejected' => [
            <<<'TWIG'
            {{ 'X'|replace({'X': '<form method="post" action="/evil"></form>'})|raw }}
            TWIG,
            'single Twig expression',
        ];

        yield '|join filter with dynamic separator and POST form fragments into |raw is rejected' => [
            <<<'TWIG'
            {{ ['<form method="post" action="/evil">', '</form>']|join(sep)|raw }}
            TWIG,
            'dynamic separator',
        ];

        yield '|join filter with dynamic separator between benign strings into |raw fails closed' => [
            <<<'TWIG'
            {{ ['<p>a</p>', '<p>b</p>']|join(sep)|raw }}
            TWIG,
            'dynamic separator',
        ];

        yield 'unrecognized filter feeding |raw fails closed' => [
            <<<'TWIG'
            {{ '>/mrof<>"live/"=noitca "tsop"=dohtem mrof<'|reverse|raw }}
            TWIG,
            'unverifiable filter "|reverse"',
        ];
    }

    #[DataProvider('safePostFormFixtures')]
    public function testPostFormAstValidatorAcceptsProperlyGuardedForms(string $template): void
    {
        $analyzer = $this->analyzer();
        $ast = $analyzer->parse($template, 'fixture.html.twig');

        self::assertSame([], $analyzer->postFormProblems($ast, 'fixture.html.twig'));
    }

    /**
     * @return iterable<string, array{string}>
     */
    public static function safePostFormFixtures(): iterable
    {
        yield 'truthy if branch on sanitized variable' => [
            <<<'TWIG'
            {%- set _action = action is not null ? action|uxor_safe_url('same_origin', null) : null -%}
            {%- if _action -%}
                <form method="post" action="{{ _action }}">
                    <input type="hidden" name="_token" value="{{ token }}">
                </form>
            {%- endif -%}
            TWIG,
        ];

        yield 'conjunctive not-null guard in elseif branch' => [
            <<<'TWIG'
            {%- set _action = action is not null ? action|uxor_safe_url('same_origin', null) : null -%}
            {%- if readOnly -%}
                <p>Read only</p>
            {%- elseif _action is not null and _token is not empty -%}
                <form action="{{ _action }}" method="post"></form>
            {%- endif -%}
            TWIG,
        ];

        yield 'De Morgan else branch of disabled disjunction' => [
            <<<'TWIG'
            {%- set _action = action is not null ? action|uxor_safe_url('same_origin', null) : null -%}
            {%- set _disabled = readOnly or _action is null or _token is empty -%}
            {%- if _disabled -%}
                <button type="button" disabled>Submit</button>
            {%- else -%}
                <twig:Card>
                    <form action="{{ _action }}" method="post"></form>
                </twig:Card>
            {%- endif -%}
            TWIG,
        ];

        yield 'literal Symfony path() route' => [
            <<<'TWIG'
            <form method="post" action="{{ path('app_logout') }}">
                <button type="submit">Sign out</button>
            </form>
            TWIG,
        ];

        yield 'GET form is not subject to POST action guard' => [
            <<<'TWIG'
            <form method="get" action="{{ view.path }}"></form>
            TWIG,
        ];

        yield 'commented-out POST form is ignored by real Twig lexer' => [
            <<<'TWIG'
            {# <form method="post" action="{{ action }}"></form> #}
            <p>Safe</p>
            TWIG,
        ];

        yield 'strict is not same as(null) guard on sanitized action' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction is not same as(null) -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
        ];

        yield 'strict !== null guard on sanitized action' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction !== null -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
        ];

        yield 'else branch of strict is same as(null) guard' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction is same as(null) -%}
                <p>Disabled</p>
            {%- else -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
        ];

        yield 'strict equality with non-empty literal string guards action' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction === '/account/delete' -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
        ];

        yield 'loose != null guard on sanitized action' => [
            <<<'TWIG'
            {%- set safeAction = action|uxor_safe_url('same_origin', null) -%}
            {%- if safeAction != null -%}
                <form method="post" action="{{ safeAction }}"></form>
            {%- endif -%}
            TWIG,
        ];

        yield 'unrelated reassignment inside direct guard preserves guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- if a -%}
                {%- set label = 'Confirm' -%}
                <form method="post" action="{{ a }}">{{ label }}</form>
            {%- endif -%}
            TWIG,
        ];

        yield 'unrelated reassignment inside derived guard preserves guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- set ok = a is not null -%}
            {%- if ok -%}
                {%- set label = 'Confirm' -%}
                {%- if showExtra -%}
                    {%- set note = 'Extra' -%}
                {%- endif -%}
                <form method="post" action="{{ a }}">{{ label }}</form>
            {%- endif -%}
            TWIG,
        ];

        yield 'reassigned action re-guarded by inner if is accepted' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- if a -%}
                {%- set a = url2|uxor_safe_url('same_origin', null) -%}
                {%- if a -%}
                    <form method="post" action="{{ a }}"></form>
                {%- endif -%}
            {%- endif -%}
            TWIG,
        ];

        yield 'reassignment in earlier mutually exclusive if branch does not invalidate elseif guard' => [
            <<<'TWIG'
            {%- set a = url1|uxor_safe_url('same_origin', null) -%}
            {%- if skip -%}
                {%- set a = url2|uxor_safe_url('same_origin', null) -%}
            {%- elseif a -%}
                <form method="post" action="{{ a }}"></form>
            {%- endif -%}
            TWIG,
        ];

        yield 'form with no method attribute defaults to GET' => [
            <<<'TWIG'
            <form action="{{ view.path }}">
                <button type="submit">Search</button>
            </form>
            TWIG,
        ];

        yield 'static dialog form method is not subject to POST action guard' => [
            <<<'TWIG'
            <form method="dialog" action="{{ raw }}">
                <button type="submit">Close</button>
            </form>
            TWIG,
        ];

        yield 'button with formmethod="post" and guarded uxor_safe_url formaction inside GET form is accepted' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            <form method="get" action="{{ view.path }}">
                {%- if _action -%}
                    <button type="submit" formmethod="post" formaction="{{ _action }}">Save</button>
                {%- endif -%}
            </form>
            TWIG,
        ];

        yield 'button with static formmethod="get" and dynamic formaction inside POST form is accepted' => [
            <<<'TWIG'
            <form method="post" action="{{ path('app_save') }}">
                <button type="submit" formmethod="get" formaction="{{ raw }}">Preview</button>
            </form>
            TWIG,
        ];

        yield 'input submit with formmethod="post" inside GET form whose action is guarded same-origin URL is accepted' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- if _action -%}
                <form method="get" action="{{ _action }}">
                    <input type="submit" formmethod="post">
                </form>
            {%- endif -%}
            TWIG,
        ];

        yield 'if-else assigning sanitized actions on all branches followed by IfNode guard is accepted' => [
            <<<'TWIG'
            {%- if flag -%}
                {%- set _action = primary|uxor_safe_url('same_origin', null) -%}
            {%- else -%}
                {%- set _action = secondary|uxor_safe_url('same_origin', null) -%}
            {%- endif -%}
            {%- if _action -%}
                <form method="post" action="{{ _action }}">
                    <input type="hidden" name="_token" value="{{ token }}">
                </form>
            {%- endif -%}
            TWIG,
        ];

        yield 'literal path() POST form with CSRF input is accepted' => [
            <<<'TWIG'
            <form method="post" action="{{ path('app_logout') }}">
                <input type="hidden" name="_csrf_token" value="{{ csrf_token('logout') }}">
                <button type="submit">Sign out</button>
            </form>
            TWIG,
        ];

        yield 'non-CSRF hidden input inside GET form is accepted' => [
            <<<'TWIG'
            <form method="get" action="{{ view.path }}">
                <input type="hidden" name="page" value="{{ page }}">
            </form>
            TWIG,
        ];

        yield 'guarded POST form emitted via |raw with sanitized action and CSRF input is accepted' => [
            <<<'TWIG'
            {%- set _action = action|uxor_safe_url('same_origin', null) -%}
            {%- if _action -%}
                {{ ('<form method="post" action="' ~ _action|e('html_attr') ~ '"><input type="hidden" name="_token" value="' ~ token|e('html_attr') ~ '"></form>')|raw }}
            {%- endif -%}
            TWIG,
        ];

        yield 'non-form static HTML emitted via |raw is accepted' => [
            <<<'TWIG'
            {%- set _separator = '<span class="h-4 w-px bg-default" aria-hidden="true"></span>' -%}
            {{ _separator|raw }}
            TWIG,
        ];

        yield 'conditional non-form static HTML emitted via |raw is accepted' => [
            <<<'TWIG'
            {{ (enabled ? '<span class="a">A</span>' : '<span class="b">B</span>')|raw }}
            TWIG,
        ];

        yield 'conditional balanced valid POST form emitted via |raw is accepted' => [
            <<<'TWIG'
            {{ (enabled ? '<form method="post" action="' ~ path('app_ok') ~ '"></form>' : '<p>Safe</p>')|raw }}
            TWIG,
        ];

        yield '16-entry benign lookup map within static branch budget is accepted' => [
            <<<'TWIG'
            {%- set _map = {
                k1: '<p>1</p>', k2: '<p>2</p>', k3: '<p>3</p>', k4: '<p>4</p>',
                k5: '<p>5</p>', k6: '<p>6</p>', k7: '<p>7</p>', k8: '<p>8</p>',
                k9: '<p>9</p>', k10: '<p>10</p>', k11: '<p>11</p>', k12: '<p>12</p>',
                k13: '<p>13</p>', k14: '<p>14</p>', k15: '<p>15</p>', k16: '<p>16</p>'
            } -%}
            {{ _map[key]|raw }}
            TWIG,
        ];

        yield 'benign static |format, |replace, and |join feeding |raw are accepted' => [
            <<<'TWIG'
            {{ '<span class="%s">ok</span>'|format('muted')|raw }}
            {{ 'a|b'|replace({'|': '\\|'})|raw }}
            {{ ['<span>a</span>', '<span>b</span>']|join(' ')|raw }}
            TWIG,
        ];
    }

    public function testRepeatedWalkAndIndependentTemplatesPreserveScopeIsolation(): void
    {
        $analyzer = $this->analyzer();

        $guardedNested = <<<'TWIG'
        {%- set _url = rawAction|uxor_safe_url('same_origin', null) -%}
        {%- if flag -%}
            {%- if _url is not null -%}
                <form method="post" action="{{ _url }}"></form>
            {%- endif -%}
        {%- else -%}
            {%- set _url = untrustedAction -%}
            <form method="post" action="{{ _url }}"></form>
        {%- endif -%}
        TWIG;

        $cleanTemplate = <<<'TWIG'
        {%- set _url = rawAction|uxor_safe_url('same_origin', null) -%}
        {%- if _url is not null -%}
            <form method="post" action="{{ _url }}"></form>
        {%- endif -%}
        TWIG;

        $nestedAst = $analyzer->parse($guardedNested, 'nested-scope.html.twig');
        $cleanAst = $analyzer->parse($cleanTemplate, 'clean-scope.html.twig');

        $firstNested = $analyzer->auditPostForms($nestedAst, 'nested-scope.html.twig');
        self::assertSame(2, $firstNested['checked']);
        self::assertCount(1, $firstNested['problems']);
        self::assertStringContainsString('nested-scope.html.twig:8:', $firstNested['problems'][0]);

        $firstClean = $analyzer->auditPostForms($cleanAst, 'clean-scope.html.twig');
        self::assertSame(['checked' => 1, 'problems' => []], $firstClean);

        // Re-walking both ASTs in reverse order must yield identical results with no stale SSA/block state.
        self::assertSame($firstNested, $analyzer->auditPostForms($nestedAst, 'nested-scope.html.twig'));
        self::assertSame($firstClean, $analyzer->auditPostForms($cleanAst, 'clean-scope.html.twig'));
    }

    public function testHtmlAttributeParserPreservesQuotedDuplicateNumericAndDynamicAttributes(): void
    {
        $analyzer = $this->analyzer();
        $exprNode = $analyzer->parse('{{ dynamicAttr }}', 'attr.html.twig')->getNode('body')->getNode('0');
        $parsed = Support\HtmlAttributeParser::parse([
            ['kind' => 'text', 'text' => ' 42="first" 42=\'second\' 007="bond" title="a = b" '],
            ['kind' => 'expr', 'node' => $exprNode, 'versions' => []],
            ['kind' => 'text', 'text' => ' method="post"'],
        ]);

        self::assertTrue($parsed['hasDynamicAttributeName']);
        self::assertCount(1, $parsed['dynamicAttributeExpressions']);
        self::assertSame($exprNode, $parsed['dynamicAttributeExpressions'][0]);

        // PHP coerces canonical integer string key "42" to int 42 while preserving "007" as a string;
        // both occurrences of 42 and all quoted/named attributes must be retained without silent drops.
        self::assertArrayHasKey(42, $parsed['attributes']);
        self::assertCount(2, $parsed['attributes'][42]);
        self::assertSame('first', Support\HtmlTagPartHelper::staticAttributeValue($parsed['attributes'][42][0]));
        self::assertSame('second', Support\HtmlTagPartHelper::staticAttributeValue($parsed['attributes'][42][1]));

        self::assertArrayHasKey('007', $parsed['attributes']);
        self::assertCount(1, $parsed['attributes']['007']);
        self::assertSame('bond', Support\HtmlTagPartHelper::staticAttributeValue($parsed['attributes']['007'][0]));

        self::assertArrayHasKey('title', $parsed['attributes']);
        self::assertSame('a = b', Support\HtmlTagPartHelper::staticAttributeValue($parsed['attributes']['title'][0]));
        self::assertArrayHasKey('method', $parsed['attributes']);
        self::assertSame('post', Support\HtmlTagPartHelper::staticAttributeValue($parsed['attributes']['method'][0]));
    }
}
