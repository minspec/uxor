<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Compares AST-derived Composer and recipe requirements against a recipe's manifest declarations.
 *
 * @phpstan-import-type TemplateDependencies from TwigAstContractAnalyzer
 */
final class ManifestDependencyAuditor
{
    /**
     * @param TemplateDependencies $deps
     * @return array{requiredComposer: list<string>, requiredRecipes: list<string>, problems: list<string>}
     */
    public static function audit(array $deps, ManifestAuditContext $context): array
    {
        $recipeReq = ManifestRecipeRequirements::collect($deps, $context);
        $requiredComposer = ManifestComposerRequirements::collect($deps, $context->templatePath, $recipeReq['hasNonIconComponent']);
        $requiredRecipes = $recipeReq['requiredRecipes'];

        $declaredComposerMap = self::buildComposerMap($context->declaration->composerPackages);
        $declaredRecipeMap = array_fill_keys($context->declaration->recipeDeps, true);
        $problems = [];

        foreach ($requiredComposer as $pkg) {
            if (!isset($declaredComposerMap[$pkg])) {
                $problems[] = \sprintf('%s (%s/manifest.json): missing direct composer dependency "%s" required by Twig AST', $context->templatePath, $context->declaration->recipeName, $pkg);
            }
        }
        foreach ($requiredRecipes as $dep) {
            if (!isset($declaredRecipeMap[$dep])) {
                $problems[] = \sprintf('%s (%s/manifest.json): missing direct recipe dependency "%s" required by Twig AST', $context->templatePath, $context->declaration->recipeName, $dep);
            }
        }
        foreach ($deps['unresolvedComponents'] as $unresolved) {
            $problems[] = \sprintf('%s:%d (%s/manifest.json): dynamic component() name cannot be statically resolved for dependency audit (%s)', $context->templatePath, $unresolved['line'], $context->declaration->recipeName, $unresolved['reason']);
        }

        return [
            'requiredComposer' => $requiredComposer,
            'requiredRecipes' => $requiredRecipes,
            'problems' => $problems,
        ];
    }

    /**
     * @param list<string> $entries
     * @return array<string, true>
     */
    private static function buildComposerMap(array $entries): array
    {
        $map = [];
        foreach ($entries as $entry) {
            $colon = strpos($entry, ':');
            $pkgName = false === $colon ? trim($entry) : trim(substr($entry, 0, $colon));
            if ('' !== $pkgName) {
                $map[$pkgName] = true;
            }
        }

        return $map;
    }
}
