<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

/**
 * Kit-wide ownership maps used to attribute Twig components and templates to recipes.
 */
final readonly class ManifestRecipeOwners
{
    /**
     * @param array<string, string> $componentOwners
     * @param array<string, string> $templateOwners
     * @param list<string> $optionalIncludedTemplates
     */
    public function __construct(
        public array $componentOwners,
        public array $templateOwners,
        public array $optionalIncludedTemplates = [],
    ) {
    }
}
