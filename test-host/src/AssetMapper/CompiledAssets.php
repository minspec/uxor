<?php

declare(strict_types=1);

namespace App\AssetMapper;

use Symfony\Component\AssetMapper\AssetMapper;
use Symfony\Component\AssetMapper\ImportMap\ImportMapGenerator;
use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Filesystem\Path;

/**
 * A warm AssetMapper build leaves old fingerprints and entrypoints in public/assets.
 * Collect and check the current compile in full before the export writes its first file.
 */
final class CompiledAssets
{
    /** @return list<string> */
    public static function paths(Filesystem $filesystem, string $public, ImportMapGenerator $imports): array
    {
        $manifest = '/assets/'.AssetMapper::MANIFEST_FILE_NAME;
        $paths = self::manifestPaths($filesystem->readFile($public.$manifest));
        $paths[] = $manifest;
        $paths[] = '/assets/'.ImportMapGenerator::IMPORT_MAP_CACHE_FILENAME;
        foreach ($imports->getEntrypointNames() as $entrypoint) {
            if (!\is_string($entrypoint)) {
                throw new \UnexpectedValueException('Expected a string AssetMapper entrypoint name.');
            }
            $paths[] = \sprintf('/assets/'.ImportMapGenerator::ENTRYPOINT_CACHE_FILENAME_PATTERN, $entrypoint);
        }

        foreach ($paths as $path) {
            if (!str_starts_with($path, '/assets/') || !Path::isBasePath('/assets', $path)) {
                throw new \UnexpectedValueException(\sprintf('Compiled asset lies outside /assets/: %s.', $path));
            }
            if (!is_file($public.$path) || !is_readable($public.$path)) {
                throw new \UnexpectedValueException(\sprintf('Compiled asset is missing or unreadable: %s.', $path));
            }
        }

        return $paths;
    }

    /** @return list<string> */
    private static function manifestPaths(string $json): array
    {
        try {
            // AssetMapperCompileCommand encodes an array of logical names to public paths,
            // including [] for an empty compile. Read it as CompiledAssetMapperConfigReader does.
            $manifest = json_decode($json, associative: true, flags: \JSON_THROW_ON_ERROR);
        } catch (\JsonException $exception) {
            throw new \UnexpectedValueException('Invalid manifest.json: '.$exception->getMessage(), previous: $exception);
        }
        if (!\is_array($manifest)) {
            throw new \UnexpectedValueException('Expected an asset map in manifest.json.');
        }

        $paths = [];
        foreach ($manifest as $logicalPath => $path) {
            if (!\is_string($path) || '' === $path) {
                throw new \UnexpectedValueException(\sprintf('Expected a non-empty path for "%s" in manifest.json.', $logicalPath));
            }
            $paths[] = $path;
        }

        return $paths;
    }
}
