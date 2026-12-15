<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

/**
 * Input bundle for auditing a parsed template's AST dependencies against a recipe manifest.
 */
final readonly class ManifestAuditContext
{
    public function __construct(
        public string $templatePath,
        public ManifestDeclaration $declaration,
        public ManifestRecipeOwners $owners,
    ) {
    }
}
