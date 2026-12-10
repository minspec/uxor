<?php

declare(strict_types=1);

namespace App\Tests\Contract;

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

        $rawJson = file_get_contents($repoRoot.'/tools/security-sinks.json');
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
            'Twig AST |raw occurrences across recipe templates must match the reviewed recipe twig-raw entries in tools/security-sinks.json.',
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

    private function analyzer(): TwigAstContractAnalyzer
    {
        self::bootKernel();

        return new TwigAstContractAnalyzer(self::getContainer()->get('twig'));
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
        $manifests = glob($root.'/*/manifest.json');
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
                new \RecursiveDirectoryIterator($templatesDir, \FilesystemIterator::SKIP_DOTS),
            );
            foreach ($iterator as $file) {
                if (!$file instanceof \SplFileInfo || !$file->isFile() || !str_ends_with($file->getFilename(), '.twig')) {
                    continue;
                }
                $absPath = str_replace('\\', '/', $file->getPathname());
                $relPath = ltrim(substr($absPath, \strlen(str_replace('\\', '/', $root))), '/');
                $content = file_get_contents($absPath);
                self::assertIsString($content);
                $templates[$relPath] = $content;
            }
        }

        ksort($templates);

        return $templates;
    }
}
