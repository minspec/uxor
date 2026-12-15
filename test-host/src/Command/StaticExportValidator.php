<?php

declare(strict_types=1);

namespace App\Command;

use Symfony\Component\AssetMapper\AssetMapper;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\DependencyInjection\Attribute\Exclude;
use Symfony\Component\Filesystem\Path;

/**
 * Validates CLI options and target staging directories before running a static preview export.
 */
#[Exclude]
final class StaticExportValidator
{
    /** @return array{dir: ?string, error: ?string, exitCode: int} */
    public static function validate(string $dir, string $basePath, string $projectDir): array
    {
        if ('' !== $basePath && !preg_match('#^(/[A-Za-z0-9._-]+)+$#', $basePath)) {
            return ['dir' => null, 'error' => \sprintf('The base path "%s" is not a URL path like "/uxor".', $basePath), 'exitCode' => Command::INVALID];
        }
        if (!is_file($projectDir.'/public/assets/'.AssetMapper::MANIFEST_FILE_NAME)) {
            return ['dir' => null, 'error' => 'No compiled assets: run "bin/console tailwind:build" and "bin/console asset-map:compile" first.', 'exitCode' => Command::FAILURE];
        }
        $cwd = getcwd();
        if (false === $cwd) {
            return ['dir' => null, 'error' => 'Could not determine the working directory for the runtime export.', 'exitCode' => Command::FAILURE];
        }
        $absoluteDir = Path::makeAbsolute($dir, $cwd);
        if (Path::isBasePath($absoluteDir, $projectDir)) {
            return ['dir' => null, 'error' => 'Choose a dedicated directory for the runtime export.', 'exitCode' => Command::INVALID];
        }
        foreach (['assets', 'preview'] as $name) {
            if (file_exists($absoluteDir.'/'.$name) || is_link($absoluteDir.'/'.$name)) {
                return ['dir' => null, 'error' => \sprintf('The runtime export path %s already exists. Choose an empty staging directory.', $absoluteDir.'/'.$name), 'exitCode' => Command::INVALID];
            }
        }

        return ['dir' => $absoluteDir, 'error' => null, 'exitCode' => Command::SUCCESS];
    }
}
