<?php

namespace App\Tests\Dropzone;

use Composer\Semver\Comparator;
use Composer\Semver\Semver;
use PHPUnit\Framework\TestCase;
use Symfony\Component\Filesystem\Filesystem;

final class DropzoneSupportedVersionsTest extends TestCase
{
    private const PACKAGE = 'symfony/ux-dropzone';
    private const MINIMUM_VERSION = '3.8';

    public function testTheTestHostUsesTheRangeSupportedByTheRecipe(): void
    {
        $manifest = self::readJson('dropzone/manifest.json');
        $manifestDependencies = $manifest['dependencies'] ?? null;
        self::assertIsArray($manifestDependencies);
        $composerDependencies = $manifestDependencies['composer'] ?? null;
        self::assertIsArray($composerDependencies);
        $dependencies = array_filter(
            $composerDependencies,
            static fn (mixed $dependency): bool => \is_string($dependency) && explode(':', $dependency, 2)[0] === self::PACKAGE,
        );
        $range = '^'.self::MINIMUM_VERSION;
        self::assertSame([self::PACKAGE.':'.$range], array_values($dependencies), 'The recipe must declare its supported range exactly once.');

        $composer = self::readJson('test-host/composer.json');
        $require = $composer['require'] ?? null;
        self::assertIsArray($require);
        self::assertSame($range, $require[self::PACKAGE] ?? null, 'The test host must require the same range as the recipe.');

        $lock = self::readJson('test-host/composer.lock');
        $packages = $lock['packages'] ?? null;
        self::assertIsArray($packages);
        $version = null;
        foreach ($packages as $package) {
            if (\is_array($package) && ($package['name'] ?? null) === self::PACKAGE) {
                $version = $package['version'] ?? null;
            }
        }
        self::assertIsString($version, 'The test host must lock a runtime version of '.self::PACKAGE.'.');
        self::assertTrue(Semver::satisfies($version, $range), \sprintf('The test host locks %s %s, which does not satisfy %s.', self::PACKAGE, $version, $range));
    }

    public function testTheReadmeNamesNoDropzone3VersionBelowTheSupportFloor(): void
    {
        $readme = (new Filesystem())->readFile(\dirname(__DIR__, 3).'/dropzone/README.md');
        preg_match_all('/(?<![\d.])3\.\d+(?:\.\d+)?(?![\d.])/', $readme, $matches);
        $unsupported = array_filter($matches[0], static fn (string $version): bool => Comparator::lessThan($version, self::MINIMUM_VERSION));
        self::assertSame([], $unsupported, 'dropzone/README.md names Dropzone versions below the supported floor.');
    }

    /** @return array<array-key, mixed> */
    private static function readJson(string $path): array
    {
        $data = json_decode((new Filesystem())->readFile(\dirname(__DIR__, 3).'/'.$path), true, flags: \JSON_THROW_ON_ERROR);
        self::assertIsArray($data, $path.' must contain a JSON object.');

        return $data;
    }
}
