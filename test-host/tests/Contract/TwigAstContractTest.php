<?php

declare(strict_types=1);

namespace App\Tests\Contract;

use App\Tests\Support\HostServices;
use PHPUnit\Framework\Attributes\DataProvider;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;
use Symfony\UX\Toolkit\Component\PropsDeclarationParser;
use Twig\Error\SyntaxError;

/**
 * Verifies recipe Twig templates against real parsed Twig ASTs (via Environment::parse()) and
 * Symfony UX Toolkit's real PropsDeclarationParser.
 */
final class TwigAstContractTest extends KernelTestCase
{
    use HostServices;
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

    public function testEveryRecipeRawFilterMatchesSecuritySinksAllowlistAndNoRecipeDisablesAutoescape(): void
    {
        $analyzer = $this->analyzer();
        $templates = $this->recipeTemplates();
        $repoRoot = $this->repoRoot();

        /** @var array<string, int> $actualRawCounts */
        $actualRawCounts = [];
        $autoescapeOff = [];

        foreach ($templates as $relPath => $source) {
            $ast = $analyzer->parse($source, $relPath);
            $rawLines = $analyzer->findRawFilters($ast);
            if ([] !== $rawLines) {
                $actualRawCounts[$relPath] = \count($rawLines);
            }
            foreach ($analyzer->findAutoescapeOff($ast) as $line) {
                $autoescapeOff[] = \sprintf('%s:%d: disables Twig autoescaping', $relPath, $line);
            }
        }

        self::assertSame([], $autoescapeOff, implode("\n", $autoescapeOff));

        $rawJson = file_get_contents($repoRoot.'/config/security/sinks.json');
        self::assertIsString($rawJson);
        /** @var list<array{path: string, rule: string, contains: string, count: int, reason: string}> $allowlist */
        $allowlist = json_decode($rawJson, true, 512, \JSON_THROW_ON_ERROR);

        /** @var array<string, int> $expectedRawCounts */
        $expectedRawCounts = [];
        foreach ($allowlist as $entry) {
            if ('twig-raw' !== $entry['rule']) {
                continue;
            }
            $slash = strpos($entry['path'], '/');
            if (false === $slash) {
                continue;
            }
            $topDir = substr($entry['path'], 0, $slash);
            if (!is_file($repoRoot.'/'.$topDir.'/manifest.json')) {
                continue;
            }
            $expectedRawCounts[$entry['path']] = ($expectedRawCounts[$entry['path']] ?? 0) + $entry['count'];
        }

        ksort($actualRawCounts);
        ksort($expectedRawCounts);

        self::assertSame(
            $expectedRawCounts,
            $actualRawCounts,
            'Twig AST |raw occurrences across recipe templates must match the reviewed recipe twig-raw entries in config/security/sinks.json.',
        );
    }

    public function testEveryRecipePropsDeclarationParsesCleanlyWithToolkitPropsDeclarationParser(): void
    {
        $analyzer = $this->analyzer();
        $parser = new PropsDeclarationParser();
        $templates = $this->recipeTemplates();

        $parsedWithProps = 0;
        $errors = [];

        foreach ($templates as $relPath => $source) {
            $ast = $analyzer->parse($source, $relPath);
            $propsNodes = $analyzer->findPropsNodes($ast);
            $declaration = $parser->parse($source);

            if ([] !== $propsNodes) {
                ++$parsedWithProps;
                if (null === $declaration) {
                    $errors[] = \sprintf('%s: Twig AST contains a PropsNode but PropsDeclarationParser returned null', $relPath);
                    continue;
                }
                /** @var list<string> $astNames */
                $astNames = $propsNodes[0]->getAttribute('names');
                if ($astNames !== $declaration->names()) {
                    $errors[] = \sprintf(
                        '%s: PropsDeclarationParser names (%s) differ from Twig PropsNode names (%s)',
                        $relPath,
                        implode(', ', $declaration->names()),
                        implode(', ', $astNames),
                    );
                }
            } elseif (null !== $declaration) {
                $errors[] = \sprintf('%s: PropsDeclarationParser found props without a Twig PropsNode in AST', $relPath);
            }
        }

        self::assertSame([], $errors, implode("\n", $errors));
        self::assertGreaterThan(80, $parsedWithProps, 'Expected to verify props declarations across component recipes.');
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
            foreach ($audit['problems'] as $problem) {
                $problems[] = $problem;
            }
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

    public function testEveryRecipeManifestDeclaresTwigAstDependenciesAndValidProps(): void
    {
        $analyzer = $this->analyzer();
        $propsParser = new PropsDeclarationParser();
        $root = $this->repoRoot();
        $templates = $this->recipeTemplates();

        $manifests = glob($root.'/*/manifest.json');
        self::assertIsArray($manifests);
        sort($manifests);

        /** @var array<string, array{composer: list<string>, recipe: list<string>}> $recipeDeclaredDeps */
        $recipeDeclaredDeps = [];
        /** @var array<string, string> $componentOwners */
        $componentOwners = [];
        /** @var array<string, string> $templateOwners */
        $templateOwners = [];

        foreach ($manifests as $manifestPath) {
            $recipeName = basename(\dirname($manifestPath));
            $raw = file_get_contents($manifestPath);
            self::assertIsString($raw);
            $decoded = json_decode($raw, true, 512, \JSON_THROW_ON_ERROR);
            self::assertIsArray($decoded);
            $deps = $decoded['dependencies'] ?? [];
            self::assertIsArray($deps);
            $rawComposer = $deps['composer'] ?? [];
            self::assertIsArray($rawComposer);
            $composerDeps = array_values(array_filter($rawComposer, 'is_string'));
            $rawRecipe = $deps['recipe'] ?? [];
            self::assertIsArray($rawRecipe);
            $recipeDeps = array_values(array_filter($rawRecipe, 'is_string'));
            $recipeDeclaredDeps[$recipeName] = [
                'composer' => $composerDeps,
                'recipe' => $recipeDeps,
            ];
        }

        foreach (array_keys($templates) as $relPath) {
            $slash = strpos($relPath, '/templates/');
            self::assertNotFalse($slash, \sprintf('Expected recipe template under /templates/: %s', $relPath));
            $recipeName = substr($relPath, 0, $slash);
            $logicalPath = substr($relPath, $slash + \strlen('/templates/'));
            $templateOwners[$logicalPath] = $recipeName;
            if (str_starts_with($logicalPath, 'components/') && str_ends_with($logicalPath, '.html.twig')) {
                $compName = str_replace('/', ':', substr($logicalPath, \strlen('components/'), -\strlen('.html.twig')));
                $componentOwners[$compName] = $recipeName;
            }
        }

        $optionalFormThemeWidgetHooks = [
            'form/uxor_date_picker_widget.html.twig',
            'form/uxor_dropzone_widget.html.twig',
            'form/uxor_editor_widget.html.twig',
            'form/uxor_markdown_widget.html.twig',
        ];

        $auditedTemplates = 0;
        $problems = [];
        foreach ($templates as $relPath => $source) {
            $slash = strpos($relPath, '/');
            self::assertNotFalse($slash);
            $recipeName = substr($relPath, 0, $slash);
            $ast = $analyzer->parse($source, $relPath);

            $audit = $analyzer->auditManifestDependencies(
                $ast,
                $relPath,
                $recipeName,
                $recipeDeclaredDeps[$recipeName]['composer'],
                $recipeDeclaredDeps[$recipeName]['recipe'],
                $componentOwners,
                $templateOwners,
                'form-theme' === $recipeName ? $optionalFormThemeWidgetHooks : [],
            );
            ++$auditedTemplates;
            foreach ($audit['problems'] as $problem) {
                $problems[] = $problem;
            }

            $propsNodes = $analyzer->findPropsNodes($ast);
            $declaration = $propsParser->parse($source);
            if ([] !== $propsNodes && null === $declaration) {
                $problems[] = \sprintf('%s: Twig AST contains PropsNode but PropsDeclarationParser failed to parse it', $relPath);
            }
        }

        self::assertGreaterThanOrEqual(160, $auditedTemplates, 'Expected to audit manifest dependencies across all recipe templates.');
        self::assertSame([], $problems, implode("\n", $problems));
    }

    public function testManifestDependencyAstAuditDetectsMissingPackagesAndIgnoresCommentsAndStrings(): void
    {
        $analyzer = $this->analyzer();
        $componentOwners = ['Button' => 'button', 'Card' => 'card'];
        $templateOwners = [
            'layouts/auth.html.twig' => 'layouts',
            'form/uxor_layout.html.twig' => 'form-theme',
            'partials/box.html.twig' => 'box',
            'wrappers/frame.html.twig' => 'frame',
            'traits/shared.html.twig' => 'shared',
        ];

        // Defective witness 1: html_cva() declared with twig/html-extra but missing twig/extra-bundle.
        $cvaTemplate = "{%- props variant = 'brand' -%}\n{%- set s = html_cva(base: 'btn', variants: { variant: { brand: 'a' } }) -%}<div class=\"{{ s.apply({variant: variant}) }}\"></div>";
        $cvaAst = $analyzer->parse($cvaTemplate, 'sample/templates/components/Sample.html.twig');
        $cvaMissingExtra = $analyzer->auditManifestDependencies(
            $cvaAst,
            'sample/templates/components/Sample.html.twig',
            'sample',
            ['twig/html-extra:^3.24', 'symfony/ux-twig-component:^2.20'],
            [],
            $componentOwners,
            $templateOwners,
        );
        self::assertCount(1, $cvaMissingExtra['problems']);
        self::assertStringContainsString('twig/extra-bundle', $cvaMissingExtra['problems'][0]);

        // Healthy baseline for html_cva() with twig/extra-bundle added.
        $cvaHealthy = $analyzer->auditManifestDependencies(
            $cvaAst,
            'sample/templates/components/Sample.html.twig',
            'sample',
            ['twig/html-extra:^3.24', 'twig/extra-bundle:^3.24', 'symfony/ux-twig-component:^2.20'],
            [],
            $componentOwners,
            $templateOwners,
        );
        self::assertSame([], $cvaHealthy['problems']);

        // Defective witness 2: ux_icon, tailwind_classes, <twig:Button>, uxor_safe_url, and extends/include/use/embed/form_theme.
        $richTemplate = <<<'TWIG'
        {%- extends 'layouts/auth.html.twig' -%}
        {%- use 'traits/shared.html.twig' -%}
        {%- block body -%}
            {%- form_theme form 'form/uxor_layout.html.twig' -%}
            {%- include 'partials/box.html.twig' -%}
            {%- embed 'wrappers/frame.html.twig' -%}
                {%- block inner -%}
                    <a href="{{ href|uxor_safe_url }}" class="{{ 'p-2'|tailwind_classes }}">
                        {{ ux_icon('lucide:check') }}
                        <twig:Button>Go</twig:Button>
                    </a>
                {%- endblock -%}
            {%- endembed -%}
        {%- endblock -%}
        TWIG;
        $richAst = $analyzer->parse($richTemplate, 'sample/templates/pages/rich.html.twig');
        $richMissing = $analyzer->auditManifestDependencies(
            $richAst,
            'sample/templates/pages/rich.html.twig',
            'sample',
            [],
            [],
            $componentOwners,
            $templateOwners,
        );
        self::assertSame(['symfony/ux-icons', 'tales-from-a-dev/twig-tailwind-extra'], $richMissing['requiredComposer']);
        self::assertSame(['attributes', 'box', 'button', 'form-theme', 'frame', 'layouts', 'shared'], $richMissing['requiredRecipes']);
        self::assertCount(9, $richMissing['problems']);

        // Healthy baseline for richTemplate when every required Composer package and direct recipe is declared.
        $richHealthy = $analyzer->auditManifestDependencies(
            $richAst,
            'sample/templates/pages/rich.html.twig',
            'sample',
            ['symfony/ux-icons:^2.20', 'tales-from-a-dev/twig-tailwind-extra:^1.3'],
            ['attributes', 'box', 'button', 'form-theme', 'frame', 'layouts', 'shared'],
            $componentOwners,
            $templateOwners,
        );
        self::assertSame([], $richHealthy['problems']);

        // Unaffected control: comments and auto-escaped string variables containing directives/calls/markup
        // require zero dependencies and trigger zero findings across all audits.
        $commentAndStringTemplate = <<<'TWIG'
        {# <form method="post" action="/evil"></form> {{ ux_icon('tabler:skull') }} {{ html_cva() }} {{ 'a'|tailwind_classes }} <twig:Button /> {% extends 'layouts/auth.html.twig' %} #}
        {%- set literal = "html_cva() ux_icon('tabler:skull') <twig:Button /> <form method='post' action='/evil'></form>" -%}
        <p>{{ literal }}</p>
        TWIG;
        $controlAst = $analyzer->parse($commentAndStringTemplate, 'sample/templates/components/Control.html.twig');
        $controlDepAudit = $analyzer->auditManifestDependencies(
            $controlAst,
            'sample/templates/components/Control.html.twig',
            'sample',
            [],
            [],
            $componentOwners,
            $templateOwners,
        );
        self::assertSame([], $controlDepAudit['requiredComposer']);
        self::assertSame([], $controlDepAudit['requiredRecipes']);
        self::assertSame([], $controlDepAudit['problems']);
        self::assertSame([], $analyzer->postFormProblems($controlAst, 'sample/templates/components/Control.html.twig'));
        self::assertSame(['checked' => 0, 'problems' => []], $analyzer->auditIcons($controlAst, 'sample/templates/components/Control.html.twig'));

        // Variable-driven component(cmp): missing direct recipe dependency IS detected.
        $varCompAst = $analyzer->parse("{%- set cmp = 'Button' -%}{{ component(cmp) }}", 'sample/templates/pages/var_comp.html.twig');
        $varCompMissing = $analyzer->auditManifestDependencies(
            $varCompAst,
            'sample/templates/pages/var_comp.html.twig',
            'sample',
            [],
            [],
            $componentOwners,
            $templateOwners,
        );
        self::assertSame(['button'], $varCompMissing['requiredRecipes']);
        self::assertCount(1, $varCompMissing['problems']);
        self::assertStringContainsString('missing direct recipe dependency "button"', $varCompMissing['problems'][0]);

        $varCompHealthy = $analyzer->auditManifestDependencies(
            $varCompAst,
            'sample/templates/pages/var_comp.html.twig',
            'sample',
            [],
            ['button'],
            $componentOwners,
            $templateOwners,
        );
        self::assertSame([], $varCompHealthy['problems']);

        // Variable-driven component(icon_cmp) holding ux:icon requires symfony/ux-icons.
        $varIconCompAst = $analyzer->parse("{%- set icon_cmp = 'ux:icon' -%}{{ component(icon_cmp, {name: 'lucide:check'}) }}", 'sample/templates/pages/var_icon.html.twig');
        $varIconMissing = $analyzer->auditManifestDependencies(
            $varIconCompAst,
            'sample/templates/pages/var_icon.html.twig',
            'sample',
            [],
            [],
            $componentOwners,
            $templateOwners,
        );
        self::assertSame(['symfony/ux-icons'], $varIconMissing['requiredComposer']);
        self::assertCount(1, $varIconMissing['problems']);
        self::assertStringContainsString('symfony/ux-icons', $varIconMissing['problems'][0]);

        // Unresolved dynamic component(unknown_var) fails closed in manifest dependency audit.
        $unknownCompAst = $analyzer->parse('{{ component(unknown_var) }}', 'sample/templates/pages/unknown_comp.html.twig');
        $unknownCompAudit = $analyzer->auditManifestDependencies(
            $unknownCompAst,
            'sample/templates/pages/unknown_comp.html.twig',
            'sample',
            [],
            [],
            $componentOwners,
            $templateOwners,
        );
        self::assertNotSame([], $unknownCompAudit['problems']);
        self::assertStringContainsString('unbound variable "unknown_var"', $unknownCompAudit['problems'][0]);

        // Real form-theme uxor_layout.html.twig resolves {{ component(_control, _attrs) }} through
        // local block('uxor_control') callers: dropping input, checkbox, or radio fails RED.
        $formThemeSource = file_get_contents($this->repoRoot().'/form-theme/templates/form/uxor_layout.html.twig');
        self::assertIsString($formThemeSource);
        $formThemeAst = $analyzer->parse($formThemeSource, 'form-theme/templates/form/uxor_layout.html.twig');
        $formThemeOwners = [
            'FormField' => 'form-field',
            'Input' => 'input',
            'Select' => 'select',
            'Textarea' => 'textarea',
            'Checkbox' => 'checkbox',
            'Radio' => 'radio',
            'Label' => 'label',
            'Button' => 'button',
        ];
        $formThemeMissingDynamic = $analyzer->auditManifestDependencies(
            $formThemeAst,
            'form-theme/templates/form/uxor_layout.html.twig',
            'form-theme',
            ['symfony/form', 'tales-from-a-dev/twig-tailwind-extra:^1.3.0'],
            ['attributes', 'form-field', 'select', 'textarea', 'label', 'button'],
            $formThemeOwners,
            [],
            [
                'form/uxor_date_picker_widget.html.twig',
                'form/uxor_dropzone_widget.html.twig',
                'form/uxor_editor_widget.html.twig',
                'form/uxor_markdown_widget.html.twig',
            ],
        );
        self::assertContains('input', $formThemeMissingDynamic['requiredRecipes']);
        self::assertContains('checkbox', $formThemeMissingDynamic['requiredRecipes']);
        self::assertContains('radio', $formThemeMissingDynamic['requiredRecipes']);
        self::assertCount(3, $formThemeMissingDynamic['problems']);
        self::assertStringContainsString('"checkbox"', implode("\n", $formThemeMissingDynamic['problems']));
        self::assertStringContainsString('"input"', implode("\n", $formThemeMissingDynamic['problems']));
        self::assertStringContainsString('"radio"', implode("\n", $formThemeMissingDynamic['problems']));
    }

    public function testRawFilterAndAutoescapeAstDetectionHandlesWhitespaceEmbeddedBlocksAndComments(): void
    {
        $analyzer = $this->analyzer();

        $unsafeWhitespace = $analyzer->parse("<div>{{ html | raw }}\n{{ other\n  |\n  raw }}</div>", 'raw.html.twig');
        self::assertCount(2, $analyzer->findRawFilters($unsafeWhitespace));

        $unsafeEmbedded = $analyzer->parse('<twig:Card>{{ trusted | raw }}</twig:Card>', 'embedded-raw.html.twig');
        self::assertCount(1, $analyzer->findRawFilters($unsafeEmbedded));

        $unsafeAutoescape = $analyzer->parse('{% autoescape false %}{{ html }}{% endautoescape %}', 'autoescape.html.twig');
        self::assertCount(1, $analyzer->findAutoescapeOff($unsafeAutoescape));

        $safeCommentAndString = $analyzer->parse("{# {{ html|raw }} {% autoescape false %} #}\n{{ 'html | raw' }}", 'safe.html.twig');
        self::assertSame([], $analyzer->findRawFilters($safeCommentAndString));
        self::assertSame([], $analyzer->findAutoescapeOff($safeCommentAndString));
    }

    public function testMalformedPropsDeclarationFailsBothTwigAstAndPropsDeclarationParser(): void
    {
        $malformed = "{%- props broken = [ -%}\n<div></div>";
        $parser = new PropsDeclarationParser();
        self::assertNull($parser->parse($malformed));

        $analyzer = $this->analyzer();
        $this->expectException(SyntaxError::class);
        $analyzer->parse($malformed, 'malformed-props.html.twig');
    }

    public function testManifestDrivenTemplateDiscoveryAuditsNonStandardCopyFilesSources(): void
    {
        $scratchRoot = sys_get_temp_dir().'/uxor-ast-manifest-'.bin2hex(random_bytes(8));
        try {
            $files = [
                'dir-mapped/manifest.json' => json_encode([
                    'copy-files' => [
                        'views/' => 'templates/',
                        'assets/' => 'assets/',
                    ],
                ], \JSON_THROW_ON_ERROR),
                'dir-mapped/views/components/UnsafeDir.html.twig' => '<form method="post" action="{{ raw }}"></form>',
                'dir-mapped/assets/app.js' => 'export default {};',
                'file-mapped/manifest.json' => json_encode([
                    'copy-files' => [
                        'alt/form.html.twig' => 'templates/components/Form.html.twig',
                    ],
                ], \JSON_THROW_ON_ERROR),
                'file-mapped/alt/form.html.twig' => '<form method="p&#111;st" action="{{ raw }}"></form>',
                'placeholder-mapped/manifest.json' => json_encode([
                    'copy-files' => [
                        'custom/' => '%COMPONENTS_DIR%/',
                    ],
                ], \JSON_THROW_ON_ERROR),
                'placeholder-mapped/custom/Safe.html.twig' => "<form method=\"post\" action=\"{{ path('app_submit') }}\"></form>",
            ];

            foreach ($files as $relPath => $content) {
                $absPath = $scratchRoot.'/'.$relPath;
                $dir = \dirname($absPath);
                if (!is_dir($dir)) {
                    self::assertTrue(mkdir($dir, 0o777, true));
                }
                self::assertNotFalse(file_put_contents($absPath, $content));
            }

            $discovered = $this->recipeTemplatesFromManifests($scratchRoot);
            self::assertSame(
                [
                    'dir-mapped/views/components/UnsafeDir.html.twig',
                    'file-mapped/alt/form.html.twig',
                    'placeholder-mapped/custom/Safe.html.twig',
                ],
                array_keys($discovered),
            );

            $analyzer = $this->analyzer();
            $problemsByPath = [];
            foreach ($discovered as $relPath => $source) {
                $ast = $analyzer->parse($source, $relPath);
                $problemsByPath[$relPath] = $analyzer->postFormProblems($ast, $relPath);
            }

            self::assertNotSame([], $problemsByPath['dir-mapped/views/components/UnsafeDir.html.twig']);
            self::assertStringContainsString('uxor_safe_url', implode("\n", $problemsByPath['dir-mapped/views/components/UnsafeDir.html.twig']));
            self::assertNotSame([], $problemsByPath['file-mapped/alt/form.html.twig']);
            self::assertStringContainsString('uxor_safe_url', implode("\n", $problemsByPath['file-mapped/alt/form.html.twig']));
            self::assertSame([], $problemsByPath['placeholder-mapped/custom/Safe.html.twig']);
        } finally {
            $this->removeDirectory($scratchRoot);
        }
    }

    private function analyzer(): TwigAstContractAnalyzer
    {
        self::bootKernel();

        return new TwigAstContractAnalyzer(self::hostTwig());
    }

    private function repoRoot(): string
    {
        return \dirname(__DIR__, 3);
    }

    /**
     * @return array<string, string> Map of repo-relative path -> template source
     */
    private function recipeTemplates(): array
    {
        $root = $this->repoRoot();
        $manifestTemplates = $this->recipeTemplatesFromManifests($root);
        $physicalTemplates = $this->physicalRecipeTemplates($root);

        self::assertSame(
            array_keys($physicalTemplates),
            array_keys($manifestTemplates),
            'Manifest-installable recipe .twig templates must match physical <recipe>/templates/**/*.twig files with no unmapped templates.',
        );

        return $manifestTemplates;
    }

    /**
     * Resolve every installable `.twig` template mapped into `templates/` by each recipe's
     * `manifest.json` `copy-files` entries (supporting both directory mappings and file mappings).
     *
     * @return array<string, string> Map of kit-relative source path -> template source
     */
    private function recipeTemplatesFromManifests(string $root): array
    {
        $normalizedRoot = rtrim(str_replace('\\', '/', $root), '/');
        $manifests = glob($normalizedRoot.'/*/manifest.json');
        self::assertIsArray($manifests);
        sort($manifests);

        $templates = [];
        foreach ($manifests as $manifestPath) {
            $recipeDir = str_replace('\\', '/', \dirname($manifestPath));
            $recipeName = basename($recipeDir);
            $rawManifest = file_get_contents($manifestPath);
            self::assertIsString($rawManifest);
            $manifest = json_decode($rawManifest, true, 512, \JSON_THROW_ON_ERROR);
            self::assertIsArray($manifest, \sprintf('%s must decode to a JSON object.', $manifestPath));

            $copyFiles = $manifest['copy-files'] ?? [];
            self::assertIsArray($copyFiles, \sprintf('%s "copy-files" must be an object.', $manifestPath));

            foreach ($copyFiles as $rawSource => $rawDestination) {
                self::assertIsString($rawSource);
                self::assertIsString($rawDestination);

                $sourceRel = $this->normalizeRelativeManifestPath($rawSource, $manifestPath);
                $destExpanded = strtr($rawDestination, [
                    '%COMPONENTS_DIR%' => 'templates/components',
                    '%CONTROLLERS_DIR%' => 'assets/controllers',
                ]);
                $destNormalized = str_replace('\\', '/', $destExpanded);
                $destEndsWithSlash = str_ends_with($destNormalized, '/');
                $destRel = $this->normalizeRelativeManifestPath($destNormalized, $manifestPath);

                $sourceAbs = '' === $sourceRel ? $recipeDir : $recipeDir.'/'.$sourceRel;
                self::assertTrue(
                    is_dir($sourceAbs) || is_file($sourceAbs),
                    \sprintf('%s copy-files source "%s" does not exist.', $manifestPath, $rawSource),
                );

                if (is_dir($sourceAbs)) {
                    $iterator = new \RecursiveIteratorIterator(
                        new \RecursiveCallbackFilterIterator(
                            new \RecursiveDirectoryIterator($sourceAbs, \FilesystemIterator::SKIP_DOTS),
                            static fn (mixed $file): bool => $file instanceof \SplFileInfo && !str_starts_with($file->getFilename(), '.'),
                        ),
                    );
                    foreach ($iterator as $file) {
                        if (!$file instanceof \SplFileInfo || !$file->isFile()) {
                            continue;
                        }
                        $absPath = str_replace('\\', '/', $file->getPathname());
                        $subRel = ltrim(substr($absPath, \strlen($sourceAbs)), '/');
                        $installedDest = '' === $destRel ? $subRel : $destRel.'/'.$subRel;
                        if (!str_starts_with($installedDest, 'templates/') || !str_ends_with(strtolower($installedDest), '.twig')) {
                            continue;
                        }
                        $relPath = $recipeName.'/'.ltrim(substr($absPath, \strlen($recipeDir)), '/');
                        $content = file_get_contents($absPath);
                        self::assertIsString($content);
                        $templates[$relPath] = $content;
                    }
                    continue;
                }

                $installedDest = $destEndsWithSlash
                    ? ('' === $destRel ? basename($sourceAbs) : $destRel.'/'.basename($sourceAbs))
                    : $destRel;
                if (!str_starts_with($installedDest, 'templates/') || (!str_ends_with(strtolower($installedDest), '.twig') && !str_ends_with(strtolower($sourceAbs), '.twig'))) {
                    continue;
                }
                $relPath = $recipeName.'/'.ltrim(substr($sourceAbs, \strlen($recipeDir)), '/');
                $content = file_get_contents($sourceAbs);
                self::assertIsString($content);
                $templates[$relPath] = $content;
            }
        }

        ksort($templates);

        return $templates;
    }

    /**
     * @return array<string, string> Map of kit-relative path -> template source for physical recipe templates
     */
    private function physicalRecipeTemplates(string $root): array
    {
        $normalizedRoot = rtrim(str_replace('\\', '/', $root), '/');
        $manifests = glob($normalizedRoot.'/*/manifest.json');
        self::assertIsArray($manifests);
        sort($manifests);

        $templates = [];
        foreach ($manifests as $manifestPath) {
            $recipeDir = \dirname($manifestPath);
            $templatesDir = $recipeDir.'/templates';
            if (!is_dir($templatesDir)) {
                continue;
            }
            $iterator = new \RecursiveIteratorIterator(
                new \RecursiveCallbackFilterIterator(
                    new \RecursiveDirectoryIterator($templatesDir, \FilesystemIterator::SKIP_DOTS),
                    static fn (mixed $file): bool => $file instanceof \SplFileInfo && !str_starts_with($file->getFilename(), '.'),
                ),
            );
            foreach ($iterator as $file) {
                if (!$file instanceof \SplFileInfo || !$file->isFile() || !str_ends_with(strtolower($file->getFilename()), '.twig')) {
                    continue;
                }
                $absPath = str_replace('\\', '/', $file->getPathname());
                $relPath = ltrim(substr($absPath, \strlen($normalizedRoot)), '/');
                $content = file_get_contents($absPath);
                self::assertIsString($content);
                $templates[$relPath] = $content;
            }
        }

        ksort($templates);

        return $templates;
    }

    private function normalizeRelativeManifestPath(string $rawPath, string $manifestPath): string
    {
        $normalized = str_replace('\\', '/', $rawPath);
        self::assertNotSame('', $normalized, \sprintf('%s contains an empty copy-files path.', $manifestPath));
        self::assertFalse(str_contains($normalized, "\0"), \sprintf('%s contains a NUL byte in copy-files path.', $manifestPath));
        self::assertFalse(str_starts_with($normalized, '/'), \sprintf('%s copy-files path "%s" must be relative.', $manifestPath, $rawPath));
        self::assertSame(0, preg_match('/^[a-zA-Z]:\//', $normalized), \sprintf('%s copy-files path "%s" must be relative.', $manifestPath, $rawPath));

        $trimmed = trim($normalized, '/');
        if ('' === $trimmed || '.' === $trimmed) {
            return '';
        }

        $segments = [];
        foreach (explode('/', $trimmed) as $segment) {
            if ('' === $segment || '.' === $segment) {
                continue;
            }
            self::assertNotSame('..', $segment, \sprintf('%s copy-files path "%s" must not escape the directory.', $manifestPath, $rawPath));
            $segments[] = $segment;
        }

        return implode('/', $segments);
    }

    private function removeDirectory(string $dir): void
    {
        if (!is_dir($dir)) {
            return;
        }
        $iterator = new \RecursiveIteratorIterator(
            new \RecursiveDirectoryIterator($dir, \FilesystemIterator::SKIP_DOTS),
            \RecursiveIteratorIterator::CHILD_FIRST,
        );
        foreach ($iterator as $entry) {
            if (!$entry instanceof \SplFileInfo) {
                continue;
            }
            if ($entry->isDir()) {
                rmdir($entry->getPathname());
            } else {
                unlink($entry->getPathname());
            }
        }
        rmdir($dir);
    }
}
