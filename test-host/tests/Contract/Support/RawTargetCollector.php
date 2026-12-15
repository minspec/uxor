<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\Binary\ElvisBinary;
use Twig\Node\Expression\Binary\NullCoalesceBinary;
use Twig\Node\Expression\ConditionalExpression;
use Twig\Node\Expression\Filter\DefaultFilter;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\Ternary\ConditionalTernary;
use Twig\Node\Node;

/**
 * Collects every `|raw` filter target inside an expression while tracking enclosing branch polarity.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 * @phpstan-import-type RawTarget from TwigAstContractAnalyzer
 */
final class RawTargetCollector
{
    /**
     * @param VersionMap $versions
     * @param list<Assumption> $assumptions
     * @return list<RawTarget>
     */
    public static function collect(Node $node, array $versions, array $assumptions, bool $inConditional): array
    {
        if ($node instanceof FilterExpression && 'raw' === AstNodeHelper::filterName($node)) {
            return [[
                'expr' => $node->getNode('node'),
                'assumptions' => $assumptions,
                'line' => $node->getTemplateLine(),
                'conditional' => $inConditional,
            ]];
        }
        if ($node instanceof ConditionalTernary || $node instanceof ConditionalExpression) {
            return self::collectTernary($node, $versions, $assumptions, $inConditional);
        }
        if ($node instanceof ElvisBinary || $node instanceof NullCoalesceBinary) {
            return self::collectFallbackBinary($node, $versions, $assumptions);
        }
        if ($node instanceof DefaultFilter) {
            return self::collect($node->getNode('node'), $versions, $assumptions, true);
        }
        if ($node instanceof FilterExpression && 'default' === AstNodeHelper::filterName($node)) {
            return [
                ...self::collect($node->getNode('node'), $versions, $assumptions, true),
                ...self::collect($node->getNode('arguments'), $versions, $assumptions, true),
            ];
        }
        $out = [];
        foreach ($node as $child) {
            array_push($out, ...self::collect($child, $versions, $assumptions, $inConditional));
        }

        return $out;
    }

    /**
     * @param VersionMap $versions
     * @param list<Assumption> $assumptions
     * @return list<RawTarget>
     */
    private static function collectTernary(
        ConditionalTernary|ConditionalExpression $node,
        array $versions,
        array $assumptions,
        bool $inConditional,
    ): array {
        [$testKey, $trueKey, $falseKey] = $node instanceof ConditionalTernary ? ['test', 'left', 'right'] : ['expr1', 'expr2', 'expr3'];
        $test = $node->getNode($testKey);
        $out = self::collect($test, $versions, $assumptions, $inConditional);
        if ($node->hasNode($trueKey)) {
            array_push($out, ...self::collect($node->getNode($trueKey), $versions, [...$assumptions, ['expr' => $test, 'truthy' => true, 'versions' => $versions]], true));
        }
        if ($node->hasNode($falseKey)) {
            array_push($out, ...self::collect($node->getNode($falseKey), $versions, [...$assumptions, ['expr' => $test, 'truthy' => false, 'versions' => $versions]], true));
        }

        return $out;
    }

    /**
     * @param VersionMap $versions
     * @param list<Assumption> $assumptions
     * @return list<RawTarget>
     */
    private static function collectFallbackBinary(ElvisBinary|NullCoalesceBinary $node, array $versions, array $assumptions): array
    {
        $left = $node->getNode('left');
        $leftAssumptions = $node instanceof ElvisBinary ? [...$assumptions, ['expr' => $left, 'truthy' => true, 'versions' => $versions]] : $assumptions;
        $rightAssumptions = $node instanceof ElvisBinary ? [...$assumptions, ['expr' => $left, 'truthy' => false, 'versions' => $versions]] : $assumptions;

        return [
            ...self::collect($left, $versions, $leftAssumptions, true),
            ...self::collect($node->getNode('right'), $versions, $rightAssumptions, true),
        ];
    }
}
