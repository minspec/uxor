<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Symfony\UX\TwigComponent\Twig\PropsNode;
use Twig\Node\AutoEscapeNode;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\ModuleNode;
use Twig\Node\Node;

/**
 * Simple whole-module AST collectors for `|raw`, `{% autoescape false %}`, and `{% props %}`.
 */
final class AstSimpleCollector
{
    /** @return list<int> */
    public static function findRawFilters(ModuleNode $module): array
    {
        $lines = [];
        self::walk($module, static function (Node $node) use (&$lines): void {
            if ($node instanceof FilterExpression && 'raw' === AstNodeHelper::filterName($node)) {
                $lines[] = $node->getTemplateLine();
            }
        });

        return $lines;
    }

    /** @return list<int> */
    public static function findAutoescapeOff(ModuleNode $module): array
    {
        $lines = [];
        self::walk($module, static function (Node $node) use (&$lines): void {
            if ($node instanceof AutoEscapeNode && false === $node->getAttribute('value')) {
                $lines[] = $node->getTemplateLine();
            }
        });

        return $lines;
    }

    /** @return list<PropsNode> */
    public static function findPropsNodes(ModuleNode $module): array
    {
        $nodes = [];
        self::walk($module, static function (Node $node) use (&$nodes): void {
            if ($node instanceof PropsNode) {
                $nodes[] = $node;
            }
        });

        return $nodes;
    }

    /** @param callable(Node): void $visit */
    private static function walk(Node $node, callable $visit): void
    {
        $visit($node);
        foreach ($node as $child) {
            self::walk($child, $visit);
        }
        if ($node instanceof ModuleNode) {
            foreach (AstArrayHelper::embeddedTemplates($node) as $embedded) {
                self::walk($embedded, $visit);
            }
        }
    }
}
