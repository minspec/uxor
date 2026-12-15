<?php

declare(strict_types=1);

namespace App\AssetMapper;

use Symfony\Component\AssetMapper\AssetMapper;
use Symfony\Component\AssetMapper\ImportMap\ImportMapGenerator;
use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Filesystem\Path;

/**
 * A warm AssetMapper build leaves old fingerprints and entrypoints in public/assets.
 * Check current paths and decode the metadata used during rendering before copying anything.
 */
final class CompiledAssets
{
    /** @return list<string> */
    public static function paths(Filesystem $filesystem, string $public, ImportMapGenerator $imports): array
    {
        $manifest = '/assets/'.AssetMapper::MANIFEST_FILE_NAME;
        $paths = self::manifestPaths(self::readMetadata($filesystem, $public.$manifest));
        $metadata = ['/assets/'.ImportMapGenerator::IMPORT_MAP_CACHE_FILENAME];
        foreach ($imports->getEntrypointNames() as $entrypoint) {
            if (!\is_string($entrypoint)) {
                throw new \UnexpectedValueException('Expected a string AssetMapper entrypoint name.');
            }
            $metadata[] = \sprintf('/assets/'.ImportMapGenerator::ENTRYPOINT_CACHE_FILENAME_PATTERN, $entrypoint);
        }

        $paths = [...$paths, $manifest, ...$metadata];
        foreach ($paths as $path) {
            if (!str_starts_with($path, '/assets/') || !Path::isBasePath('/assets', $path)) {
                throw new \UnexpectedValueException(\sprintf('Compiled asset lies outside /assets/: %s.', $path));
            }
            if (!is_file($public.$path) || !is_readable($public.$path)) {
                throw new \UnexpectedValueException(\sprintf('Compiled asset is missing or unreadable: %s.', $path));
            }
        }

        foreach ($metadata as $path) {
            self::readMetadata($filesystem, $public.$path);
        }

        return $paths;
    }

    /** @return array<array-key, mixed> */
    private static function readMetadata(Filesystem $filesystem, string $file): array
    {
        try {
            // Match CompiledAssetMapperConfigReader, including [] for an empty compile.
            $data = json_decode($filesystem->readFile($file), associative: true, flags: \JSON_THROW_ON_ERROR);
        } catch (\JsonException $exception) {
            throw new \UnexpectedValueException('Invalid '.basename($file).': '.$exception->getMessage(), previous: $exception);
        }
        if (!\is_array($data)) {
            throw new \UnexpectedValueException('Expected a JSON array or object in '.basename($file).'.');
        }

        return $data;
    }

    /**
     * @param array<array-key, mixed> $manifest
     *
     * @return list<string>
     */
    private static function manifestPaths(array $manifest): array
    {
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
