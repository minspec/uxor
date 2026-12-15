<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\Test\TrueTest;
use Twig\Node\Node;

/**
 * Computes canonical SSA expression signatures and matches guard targets across branches.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 */
final class TargetIdentity
{
    public function __construct(
        public readonly ?string $canonicalVarKey,
        public readonly ?string $exprSignature,
    ) {}

    /**
     * @param VersionMap $exprVersions
     * @param VersionBindings $versionBindings
     */
    public function matches(Node $node, array $exprVersions, array $versionBindings): bool
    {
        if (null !== $this->canonicalVarKey) {
            $name = AstNodeHelper::variableName($node);

            return null !== $name
                && BindingTracker::canonicalVarKey(BindingTracker::varKey($name, $exprVersions), $versionBindings) === $this->canonicalVarKey;
        }
        if (null !== $this->exprSignature) {
            return self::expressionSignature($node, $exprVersions, $versionBindings) === $this->exprSignature;
        }

        return false;
    }

    /**
     * @param VersionMap $exprVersions
     * @param VersionBindings $versionBindings
     */
    public function otherSide(Node $left, Node $right, array $exprVersions, array $versionBindings): ?Node
    {
        if ($this->matches($left, $exprVersions, $versionBindings)) {
            return $right;
        }
        if ($this->matches($right, $exprVersions, $versionBindings)) {
            return $left;
        }

        return null;
    }

    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     */
    public static function expressionSignature(Node $node, array $versions, array $versionBindings): string
    {
        $node = AstNodeHelper::unwrapAutoEscape($node);
        while ($node instanceof TrueTest) {
            $node = AstNodeHelper::unwrapAutoEscape($node->getNode('node'));
        }
        $varName = AstNodeHelper::variableName($node);
        if (null !== $varName) {
            return 'VAR:'.BindingTracker::canonicalVarKey(BindingTracker::varKey($varName, $versions), $versionBindings);
        }
        $parts = [$node::class];
        foreach (['name', 'value'] as $attr) {
            if ($node->hasAttribute($attr)) {
                $parts[] = $attr.'='.json_encode($node->getAttribute($attr));
            }
        }
        foreach ($node as $key => $child) {
            $parts[] = $key.':'.self::expressionSignature($child, $versions, $versionBindings);
        }

        return implode('|', $parts);
    }
}
