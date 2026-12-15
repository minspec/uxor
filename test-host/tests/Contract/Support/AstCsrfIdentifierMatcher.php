<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\GetAttrExpression;
use Twig\Node\Expression\NameExpression;
use Twig\Node\Expression\Variable\ContextVariable;
use Twig\Node\Node;

/**
 * Detects CSRF/token identifier references in Twig tag parts and expressions.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class AstCsrfIdentifierMatcher
{
    private const PATTERN = '/(?:^|_)(?:csrf|token)(?:$|_)|(?:Csrf|Token)(?:Name)?$/';

    /** @param list<TagPart> $parts */
    public static function partsMention(array $parts): bool
    {
        return array_any(
            $parts,
            static fn (array $part): bool => 'expr' === $part['kind'] && self::nodeMentions($part['node']),
        );
    }

    public static function nodeMentions(Node $node): bool
    {
        if (self::directMatch($node)) {
            return true;
        }
        foreach ($node as $child) {
            if (self::nodeMentions($child)) {
                return true;
            }
        }

        return false;
    }

    private static function directMatch(Node $node): bool
    {
        if ($node instanceof ContextVariable || $node instanceof NameExpression) {
            return 1 === preg_match(self::PATTERN, (string) $node->getAttribute('name'));
        }
        if ($node instanceof GetAttrExpression && $node->hasNode('attribute')) {
            $attr = $node->getNode('attribute');
            $attrValue = $attr instanceof ConstantExpression ? $attr->getAttribute('value') : null;

            return \is_string($attrValue) && 1 === preg_match(self::PATTERN, $attrValue);
        }

        return false;
    }
}
