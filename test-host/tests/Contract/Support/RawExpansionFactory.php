<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Node;

/**
 * Constructors and predicates for RawExpansion values.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawExpansionFactory
{
    public const int MAX_RAW_BRANCHES = 16;

    /**
     * @param list<TagPart> $parts
     * @param list<Assumption> $assumptions
     * @return RawExpansion
     */
    public static function singleBranch(array $parts, array $assumptions): array
    {
        return [
            'branches' => [['parts' => $parts, 'assumptions' => $assumptions]],
            'overflow' => false,
            'unverifiableReasons' => [],
        ];
    }

    /**
     * @param list<Assumption> $assumptions
     * @return RawExpansion
     */
    public static function text(string $text, array $assumptions): array
    {
        return self::singleBranch([['kind' => 'text', 'text' => $text]], $assumptions);
    }

    /**
     * @param VersionMap $versions
     * @param list<Assumption> $assumptions
     * @return RawExpansion
     */
    public static function expr(Node $node, array $versions, array $assumptions): array
    {
        return self::singleBranch([['kind' => 'expr', 'node' => $node, 'versions' => $versions]], $assumptions);
    }

    /** @return RawExpansion */
    public static function unverifiable(string $reason): array
    {
        return ['branches' => [], 'overflow' => false, 'unverifiableReasons' => [$reason]];
    }

    /** @param RawExpansion $expansion */
    public static function containsText(array $expansion): bool
    {
        return array_any(
            $expansion['branches'],
            static fn (array $branch): bool => HtmlTagPartHelper::rawPartsContainText($branch['parts']),
        );
    }

    /** @param RawExpansion $expansion */
    public static function isPureStaticText(array $expansion): bool
    {
        return [] !== $expansion['branches'] && array_all(
            $expansion['branches'],
            static fn (array $branch): bool => null !== HtmlTagPartHelper::extractStaticText($branch['parts']),
        );
    }

    /**
     * @param array{expr: Node, assumptions: list<Assumption>, line: int, conditional: bool} $target
     * @param RawExpansion $expansion
     */
    public static function isMultiBranch(array $target, array $expansion): bool
    {
        $branches = $expansion['branches'];

        return $target['conditional']
            || [] !== $target['assumptions']
            || \count($branches) > 1
            || ([] !== $branches && [] !== $branches[0]['assumptions']);
    }
}
