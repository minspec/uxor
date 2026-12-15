<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\BodyNode;
use Twig\Node\Expression\ArrayExpression;
use Twig\Node\Expression\Unary\SpreadUnary;
use Twig\Node\ModuleNode;
use Twig\Node\Node;
use Twig\Node\Nodes;

/**
 * Extracts typed ArrayExpression key/value pairs, embedded templates and flattened Twig sequences.
 */
final class AstArrayHelper
{
    /** @return list<ModuleNode> */
    public static function embeddedTemplates(ModuleNode $module): array
    {
        $raw = $module->hasAttribute('embedded_templates') ? $module->getAttribute('embedded_templates') : null;
        if (!is_iterable($raw)) {
            return [];
        }

        return array_values(array_filter(
            iterator_to_array($raw, false),
            static fn (mixed $candidate): bool => $candidate instanceof ModuleNode,
        ));
    }

    /** @return list<Node> */
    public static function flattenSequence(Node $node): array
    {
        if (!\in_array($node::class, [BodyNode::class, Nodes::class, Node::class], true)) {
            return [$node];
        }
        $out = [];
        foreach ($node as $child) {
            array_push($out, ...self::flattenSequence($child));
        }

        return $out;
    }

    /** @return list<array{key: Node, value: Node}> */
    public static function keyValuePairs(ArrayExpression $array): array
    {
        $pairs = [];
        foreach ($array->getKeyValuePairs() as $pair) {
            if (\is_array($pair) && ($pair['key'] ?? null) instanceof Node && ($pair['value'] ?? null) instanceof Node) {
                $pairs[] = ['key' => $pair['key'], 'value' => $pair['value']];
            }
        }

        return $pairs;
    }

    public static function containsSpread(ArrayExpression $array): bool
    {
        return array_any(
            self::keyValuePairs($array),
            static fn (array $pair): bool => $pair['value'] instanceof SpreadUnary,
        );
    }
}
