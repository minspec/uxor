<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Determines direct recipe dependencies required by a template's Twig AST component and template references.
 *
 * @phpstan-import-type TemplateDependencies from TwigAstContractAnalyzer
 */
final class ManifestRecipeRequirements
{
    /**
     * @param TemplateDependencies $deps
     * @return array{requiredRecipes: list<string>, hasNonIconComponent: bool}
     */
    public static function collect(array $deps, ManifestAuditContext $context): array
    {
        $recipeName = $context->declaration->recipeName;
        $owners = $context->owners;
        /** @var array<string, true> $required */
        $required = [];
        $hasNonIconComponent = false;

        foreach ($deps['components'] as $componentName) {
            if ('ux:icon' === $componentName) {
                continue;
            }
            $hasNonIconComponent = true;
            self::addOwnerIfExternal($owners->componentOwners, $componentName, $recipeName, $required);
        }
        if (
            'attributes' !== $recipeName
            && (\in_array('uxor_safe_attributes', $deps['filters'], true) || \in_array('uxor_safe_url', $deps['filters'], true))
        ) {
            $required['attributes'] = true;
        }
        foreach (array_merge($deps['extends'], $deps['uses'], $deps['embeds'], $deps['formThemes']) as $tplRef) {
            self::addOwnerIfExternal($owners->templateOwners, $tplRef, $recipeName, $required);
        }
        foreach ($deps['includes'] as $includeRef) {
            if (!$includeRef['ignoreMissing'] && !\in_array($includeRef['template'], $owners->optionalIncludedTemplates, true)) {
                self::addOwnerIfExternal($owners->templateOwners, $includeRef['template'], $recipeName, $required);
            }
        }

        $list = array_keys($required);
        sort($list);

        return ['requiredRecipes' => $list, 'hasNonIconComponent' => $hasNonIconComponent];
    }

    /**
     * @param array<string, string> $ownerMap
     * @param array<string, true> $required
     */
    private static function addOwnerIfExternal(array $ownerMap, string $name, string $recipeName, array &$required): void
    {
        if (isset($ownerMap[$name]) && $ownerMap[$name] !== $recipeName) {
            $required[$ownerMap[$name]] = true;
        }
    }
}
