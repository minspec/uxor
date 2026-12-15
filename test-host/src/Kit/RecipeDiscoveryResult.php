<?php

declare(strict_types=1);

namespace App\Kit;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Accumulates directly loaded recipe Twig, asset, and Stimulus controller paths during discovery.
 */
#[Exclude]
final class RecipeDiscoveryResult
{
    /** @var array<string, null> */
    public array $twigPaths = [];

    /** @var array<string, string> */
    public array $assetPaths = [];

    /** @var list<string> */
    public array $controllerPaths;

    /** @var list<string> */
    public array $staleCopies;

    /** @param list<string> $staleCopies */
    public function __construct(
        string $resolvedProject,
        private readonly bool $escapeParameters,
        array $staleCopies,
    ) {
        $this->controllerPaths = [$escapeParameters ? '%kernel.project_dir%/assets/controllers' : $resolvedProject.'/assets/controllers'];
        $this->staleCopies = $staleCopies;
    }

    public function format(string $path): string
    {
        return $this->escapeParameters ? str_replace('%', '%%', $path) : $path;
    }
}
