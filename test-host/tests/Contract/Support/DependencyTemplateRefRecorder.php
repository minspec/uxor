<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Symfony\Bridge\Twig\Node\FormThemeNode;
use Twig\Node\EmbedNode;
use Twig\Node\IncludeNode;
use Twig\Node\Node;

/**
 * Records template-reference AST nodes (`embed`, `include`, `form_theme`) into a DependencyAccumulator.
 */
final class DependencyTemplateRefRecorder
{
    public static function record(Node $node, DependencyAccumulator $acc): void
    {
        if ($node instanceof EmbedNode) {
            if ($node->hasAttribute('index')) {
                $idx = $node->getAttribute('index');
                if (\is_int($idx) || \is_string($idx)) {
                    $acc->embedIndices[$idx] = true;
                }
            }

            return;
        }
        if ($node instanceof IncludeNode) {
            $ignoreMissing = $node->hasAttribute('ignore_missing') && (bool) $node->getAttribute('ignore_missing');
            foreach (AstLiteralHelper::extractStringLiterals($node->getNode('expr')) as $lit) {
                $acc->addInclude($lit, $ignoreMissing);
            }

            return;
        }
        if ($node instanceof FormThemeNode) {
            foreach (AstLiteralHelper::extractStringLiterals($node->getNode('resources')) as $lit) {
                $acc->formThemes[$lit] = true;
            }
        }
    }
}
