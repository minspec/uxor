<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\FunctionExpression;
use Twig\Node\Node;

/**
 * Searches Twig expression subtrees for attribute-name mentions and specific function calls.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class AstPatternMatcher
{
    /** @param list<Node> $expressions */
    public static function expressionsMentionAttribute(array $expressions, string $attributeName): bool
    {
        $pattern = '/\b'.preg_quote($attributeName, '/').'\b/i';

        return array_any(
            $expressions,
            static fn (Node $expr): bool => self::nodeMatchesDecodedConstant($expr, $pattern),
        );
    }

    /** @param list<TagPart> $parts */
    public static function partsContainFunctionCall(array $parts, string $functionName): bool
    {
        return array_any(
            $parts,
            static fn (array $part): bool => 'expr' === $part['kind'] && self::nodeContainsFunctionCall($part['node'], $functionName),
        );
    }

    public static function nodeContainsFunctionCall(Node $node, string $functionName): bool
    {
        if ($node instanceof FunctionExpression && $functionName === (string) $node->getAttribute('name')) {
            return true;
        }
        foreach ($node as $child) {
            if (self::nodeContainsFunctionCall($child, $functionName)) {
                return true;
            }
        }

        return false;
    }

    private static function nodeMatchesDecodedConstant(Node $node, string $pattern): bool
    {
        $value = $node instanceof ConstantExpression ? $node->getAttribute('value') : null;
        if (\is_string($value) && 1 === preg_match($pattern, html_entity_decode($value, \ENT_QUOTES | \ENT_HTML5, 'UTF-8'))) {
            return true;
        }
        foreach ($node as $child) {
            if (self::nodeMatchesDecodedConstant($child, $pattern)) {
                return true;
            }
        }

        return false;
    }
}
