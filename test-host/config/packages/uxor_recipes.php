<?php

declare(strict_types=1);

use App\Kit\RecipePaths;
use Symfony\Component\Config\Resource\FileResource;
use Symfony\Component\Config\Resource\GlobResource;
use Symfony\Component\DependencyInjection\ContainerBuilder;
use Symfony\Component\DependencyInjection\Loader\Configurator\ContainerConfigurator;

/**
 * Registers the kit's recipe templates, assets, and Stimulus controllers directly from `../<recipe>/` so recipe edits
 * take effect immediately without copying files into `test-host/`.
 */
return static function (ContainerConfigurator $container, ContainerBuilder $builder): void {
    /** @var string $projectDir */
    $projectDir = $builder->getParameter('kernel.project_dir');
    $kitDir = realpath($projectDir.'/..');
    if (false === $kitDir) {
        throw new \LogicException(\sprintf('Kit root "%s/.." does not exist.', $projectDir));
    }

    // Track recipe manifest discovery and template/asset/controller directories so adding or removing a recipe rebuilds
    // the container automatically in debug mode, and register a FileResource per manifest so editing copy-files inside
    // an existing manifest.json invalidates the compiled container cache too.
    $builder->addResource(new GlobResource($kitDir, '/*/manifest.json', false));
    $builder->addResource(new GlobResource($kitDir, '/*/templates', false));
    $builder->addResource(new GlobResource($kitDir, '/*/assets', false));
    $builder->addResource(new GlobResource($kitDir, '/*/assets/controllers', false));

    $paths = RecipePaths::discover($kitDir, $projectDir, escapeParameters: true);

    foreach ($paths['manifestFiles'] as $manifestPath) {
        $builder->addResource(new FileResource($manifestPath));
    }

    if ([] !== $paths['twigPaths']) {
        $container->extension('twig', [
            'paths' => $paths['twigPaths'],
        ]);
    }

    if ([] !== $paths['assetPaths']) {
        $container->extension('framework', [
            'asset_mapper' => [
                'paths' => $paths['assetPaths'],
            ],
        ]);
    }

    $container->extension('stimulus', [
        'controller_paths' => $paths['controllerPaths'],
    ]);
};
