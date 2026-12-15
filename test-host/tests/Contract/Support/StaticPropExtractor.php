<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Node;

/**
 * Extracts all reachable expressions for a named prop from static array literals or SSA variables.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 */
final class StaticPropExtractor
{
    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @return list<array{expr: ?Node, versions: VersionMap}>|null
     */
    public static function resolveNamedProp(?Node $propsNode, string $propName, array $versions, array $versionBindings): ?array
    {
        if (null === $propsNode) {
            return null;
        }
        $arrays = StaticArrayResolver::resolve($propsNode, $versions, $versionBindings);
        if ([] === $arrays) {
            return null;
        }

        /** @var list<array{expr: ?Node, versions: VersionMap}> $out */
        $out = [];
        foreach ($arrays as $arrayInfo) {
            $found = null;
            foreach (AstArrayHelper::keyValuePairs($arrayInfo['array']) as $pair) {
                $key = $pair['key'];
                if ($key instanceof ConstantExpression && $propName === $key->getAttribute('value')) {
                    $found = $pair['value'];
                    break;
                }
            }
            $out[] = ['expr' => $found, 'versions' => $arrayInfo['versions']];
        }

        return $out;
    }
}
