<?php

declare(strict_types=1);

namespace App\Tests\Contract;

use App\Tests\Contract\Support\ContractAnalyzerTestCase;
use App\Tests\Contract\Support\RecipeManifestLoader;
use Symfony\UX\Toolkit\Component\PropsDeclarationParser;
use Twig\Error\SyntaxError;

/**
 * Verifies recipe Twig templates against real parsed Twig ASTs (via Environment::parse()) and
 * Symfony UX Toolkit's real PropsDeclarationParser.
 */
final class TwigAstContractTest extends ContractAnalyzerTestCase
{
    public function testEveryRecipeRawFilterMatchesSecuritySinksAllowlistAndNoRecipeDisablesAutoescape(): void
    {
        $analyzer = $this->analyzer();
        $templates = $this->recipeTemplates();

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

        ksort($actualRawCounts);
        self::assertSame(
            RecipeManifestLoader::loadExpectedRawCounts($this->repoRoot()),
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
                $error = self::checkPropsMatch($relPath, $propsNodes[0], $declaration?->names());
                if (null !== $error) {
                    $errors[] = $error;
                }
            } elseif (null !== $declaration) {
                $errors[] = \sprintf('%s: PropsDeclarationParser found props without a Twig PropsNode in AST', $relPath);
            }
        }

        self::assertSame([], $errors, implode("\n", $errors));
        self::assertGreaterThan(80, $parsedWithProps, 'Expected to verify props declarations across component recipes.');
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

    /**
     * @param list<string>|null $declaredNames
     */
    private static function checkPropsMatch(string $relPath, \Twig\Node\Node $propsNode, ?array $declaredNames): ?string
    {
        if (null === $declaredNames) {
            return \sprintf('%s: Twig AST contains a PropsNode but PropsDeclarationParser returned null', $relPath);
        }
        /** @var list<string> $astNames */
        $astNames = $propsNode->getAttribute('names');
        if ($astNames !== $declaredNames) {
            return \sprintf(
                '%s: PropsDeclarationParser names (%s) differ from Twig PropsNode names (%s)',
                $relPath,
                implode(', ', $declaredNames),
                implode(', ', $astNames),
            );
        }

        return null;
    }
}
