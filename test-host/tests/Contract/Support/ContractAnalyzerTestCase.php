<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use App\Tests\Support\HostServices;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;

/**
 * Shared base test case for Twig AST contract test suites.
 */
abstract class ContractAnalyzerTestCase extends KernelTestCase
{
    use HostServices;

    protected function analyzer(): TwigAstContractAnalyzer
    {
        self::bootKernel();

        return new TwigAstContractAnalyzer(self::hostTwig());
    }

    protected function repoRoot(): string
    {
        return \dirname(__DIR__, 4);
    }

    /**
     * @return array<string, string> Map of repo-relative path -> template source
     */
    protected function recipeTemplates(): array
    {
        $root = $this->repoRoot();
        $manifestTemplates = RecipeTemplateDiscovery::fromManifests($root);
        $physicalTemplates = RecipeTemplateDiscovery::physicalTemplates($root);

        self::assertSame(
            array_keys($physicalTemplates),
            array_keys($manifestTemplates),
            'Manifest-installable recipe .twig templates must match physical <recipe>/templates/**/*.twig files with no unmapped templates.',
        );

        return $manifestTemplates;
    }
}
