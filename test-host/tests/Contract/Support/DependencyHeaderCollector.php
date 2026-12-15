<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\ModuleNode;

/**
 * Extracts `extends`, `embed`, and `use` template references from a Twig ModuleNode header.
 */
final class DependencyHeaderCollector
{
    public static function collect(ModuleNode $module, DependencyAccumulator $acc, bool $isEmbed): void
    {
        if ($module->hasNode('parent')) {
            foreach (AstLiteralHelper::extractStringLiterals($module->getNode('parent')) as $lit) {
                if ($isEmbed) {
                    $acc->embeds[$lit] = true;
                } else {
                    $acc->extends[$lit] = true;
                }
            }
        }
        foreach ($module->getNode('traits') as $trait) {
            if ($trait->hasNode('template')) {
                foreach (AstLiteralHelper::extractStringLiterals($trait->getNode('template')) as $lit) {
                    $acc->uses[$lit] = true;
                }
            }
        }
    }
}
