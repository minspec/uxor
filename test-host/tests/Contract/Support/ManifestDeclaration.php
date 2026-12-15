<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

/**
 * Declared manifest metadata for the recipe under dependency audit.
 */
final readonly class ManifestDeclaration
{
    /**
     * @param list<string> $composerPackages
     * @param list<string> $recipeDeps
     */
    public function __construct(
        public string $recipeName,
        public array $composerPackages,
        public array $recipeDeps,
    ) {
    }
}
