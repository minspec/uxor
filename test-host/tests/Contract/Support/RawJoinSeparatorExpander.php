<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\Unary\SpreadUnary;
use Twig\Node\Node;

/**
 * Expands `glue` and `and` separator arguments of a Twig `|join` filter.
 *
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawJoinSeparatorExpander
{
    /** @return array{RawExpansion, RawExpansion|null, list<string>} */
    public static function expand(Node $args, RawExpansionContext $ctx): array
    {
        $reasons = [];
        foreach ($args as $argNode) {
            if ($argNode instanceof SpreadUnary) {
                $reasons[] = 'unverifiable spread arguments in "|join" filter feeding |raw output';
            }
        }
        $glueNode = self::resolveArg($args, '0', 'glue');
        $andNode = self::resolveArg($args, '1', 'and');
        $glueExp = self::expandSingle($glueNode, $ctx, 'unverifiable dynamic separator in "|join" filter feeding |raw output', $reasons)
            ?? RawExpansionFactory::text('', $ctx->assumptions);
        $andExp = (null !== $andNode && !AstConstantClassifier::isNullConstant($andNode))
            ? self::expandSingle($andNode, $ctx, 'unverifiable dynamic final separator in "|join" filter feeding |raw output', $reasons)
            : null;

        return [$glueExp, $andExp, $reasons];
    }

    private static function resolveArg(Node $args, string $pos, string $name): ?Node
    {
        if ($args->hasNode($pos)) {
            return $args->getNode($pos);
        }

        return $args->hasNode($name) ? $args->getNode($name) : null;
    }

    /**
     * @param list<string> $reasons
     * @return RawExpansion|null
     */
    private static function expandSingle(?Node $node, RawExpansionContext $ctx, string $error, array &$reasons): ?array
    {
        if (null === $node) {
            return null;
        }
        $exp = RawExpressionExpander::expand($node, $ctx);
        if ($exp['overflow'] || [] !== $exp['unverifiableReasons'] || !RawExpansionFactory::isPureStaticText($exp)) {
            $reasons = RawExpansionCombiner::mergeUniqueStrings($reasons, [...$exp['unverifiableReasons'], $error]);
        }

        return $exp;
    }
}
