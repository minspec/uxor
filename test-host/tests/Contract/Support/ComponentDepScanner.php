<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Symfony\UX\TwigComponent\Twig\ComponentNode;
use Twig\Node\Expression\FunctionExpression;
use Twig\Node\Node;

/**
 * Scans Twig ComponentNode tags and `component()` function calls for dependency auditing.
 *
 * @phpstan-import-type ComponentNameResolution from TwigAstContractAnalyzer
 */
final class ComponentDepScanner
{
    public static function scanComponentNode(ComponentNode $node, BranchState $branch, AuditRun $run): void
    {
        $ctx = LookupResolutionContext::fromBranch($branch, $run);
        $resolved = ComponentNameResolver::resolve($node->getNode('component'), $ctx);
        self::recordResolved($resolved, $node->getTemplateLine(), true, $run);

        if ($node->hasNode('props')) {
            self::scanExpression($node->getNode('props'), $branch, $run);
        }
    }

    public static function scanExpression(Node $node, BranchState $branch, AuditRun $run): void
    {
        if ($node instanceof FunctionExpression && 'component' === (string) $node->getAttribute('name')) {
            $compArg = AstNodeHelper::namedOrPositionalArg($node->getNode('arguments'), '0', 'name');
            if (null === $compArg) {
                $run->recordUnresolvedComponent($node->getTemplateLine(), 'component() called without a name argument');
            } else {
                $ctx = LookupResolutionContext::fromBranch($branch, $run);
                self::recordResolved(ComponentNameResolver::resolve($compArg, $ctx), $node->getTemplateLine(), false, $run);
            }
        }
        foreach ($node as $child) {
            self::scanExpression($child, $branch, $run);
        }
    }

    /** @param ComponentNameResolution $resolved */
    private static function recordResolved(array $resolved, int $line, bool $filterHtmlLikeNames, AuditRun $run): void
    {
        foreach ($resolved['names'] as $compName) {
            if ('' === $compName) {
                continue;
            }
            if (!$filterHtmlLikeNames || 'ux:icon' === $compName || ctype_upper($compName[0])) {
                $run->recordComponent($compName);
            }
        }
        if ($resolved['unresolved']) {
            $run->recordUnresolvedComponent($line, $resolved['reason'] ?? 'unresolvable expression');
        }
    }
}
