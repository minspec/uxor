<?php

declare(strict_types=1);

namespace App\AssetMapper;

use Symfony\Component\AssetMapper\AssetMapperInterface;
use Symfony\Component\AssetMapper\AssetMapperRepository;
use Symfony\Component\AssetMapper\MappedAsset;
use Symfony\Component\DependencyInjection\Attribute\AsDecorator;
use Symfony\Component\DependencyInjection\Attribute\Autowire;
use Symfony\Component\DependencyInjection\Attribute\AutowireDecorated;
use Symfony\Component\Filesystem\Path;

/**
 * Resolves cross-recipe relative imports when recipe asset directories are mapped directly into the test host.
 *
 * AssetMapper's JavaScriptImportPathCompiler and CssAssetUrlCompiler resolve relative imports (e.g.
 * `../lib/uxor-dialog.js` from `modal/assets/controllers/uxor_modal_controller.js`) against the importing file's
 * physical directory (`modal/assets/lib/uxor-dialog.js`). Because recipe assets remain in their own `<recipe>/assets/`
 * directories instead of being copied into one tree, fall back to resolving the canonical logical path across all
 * mapped asset directories.
 */
#[AsDecorator(decorates: 'asset_mapper')]
final class RecipeAssetMapper implements AssetMapperInterface
{
    public function __construct(
        #[AutowireDecorated]
        private readonly AssetMapperInterface $inner,
        #[Autowire(service: 'asset_mapper.repository')]
        private readonly AssetMapperRepository $repository,
    ) {
    }

    public function getAsset(string $logicalPath): ?MappedAsset
    {
        return $this->inner->getAsset($logicalPath);
    }

    public function allAssets(): iterable
    {
        return $this->inner->allAssets();
    }

    public function getAssetFromSourcePath(string $sourcePath): ?MappedAsset
    {
        if (null !== $asset = $this->inner->getAssetFromSourcePath($sourcePath)) {
            return $asset;
        }

        $normalized = Path::canonicalize($sourcePath);
        foreach ($this->repository->allDirectories() as $directory => $namespace) {
            if (!\is_string($directory) || !\is_string($namespace)) {
                continue;
            }
            $base = Path::canonicalize($directory);
            if (!Path::isBasePath($base, $normalized)) {
                continue;
            }

            $relative = Path::makeRelative($normalized, $base);
            if ('' === $relative || '.' === $relative) {
                continue;
            }

            $logicalPath = '' !== $namespace ? trim($namespace, '/').'/'.$relative : $relative;
            if (null !== $asset = $this->inner->getAsset($logicalPath)) {
                return $asset;
            }
        }

        return null;
    }

    public function getPublicPath(string $logicalPath): ?string
    {
        return $this->inner->getPublicPath($logicalPath);
    }
}
