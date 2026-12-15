<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Symfony\UX\TwigComponent\Twig\PropsNode;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\FunctionExpression;
use Twig\Node\ModuleNode;
use Twig\Node\Node;

/**
 * Walks a Twig AST and its embedded modules to collect function, filter, prop, and template references.
 */
final class DependencyNodeWalker
{
    public static function walk(Node $node, DependencyAccumulator $acc): void
    {
        self::recordNode($node, $acc);

        foreach ($node as $child) {
            self::walk($child, $acc);
        }

        if ($node instanceof ModuleNode) {
            foreach (AstArrayHelper::embeddedTemplates($node) as $subModule) {
                self::recordEmbeddedHeader($subModule, $acc);
                self::walk($subModule, $acc);
            }
        }
    }

    private static function recordNode(Node $node, DependencyAccumulator $acc): void
    {
        if ($node instanceof PropsNode) {
            $acc->hasProps = true;
        } elseif ($node instanceof FunctionExpression) {
            DependencyExprRecorder::recordFunction($node, $acc);
        } elseif ($node instanceof FilterExpression) {
            DependencyExprRecorder::recordFilter($node, $acc);
        } else {
            DependencyTemplateRefRecorder::record($node, $acc);
        }
    }

    private static function recordEmbeddedHeader(ModuleNode $subModule, DependencyAccumulator $acc): void
    {
        if (!$subModule->hasAttribute('index')) {
            return;
        }
        $subIdx = $subModule->getAttribute('index');
        if ((\is_int($subIdx) || \is_string($subIdx)) && isset($acc->embedIndices[$subIdx])) {
            DependencyHeaderCollector::collect($subModule, $acc, true);
        }
    }
}
