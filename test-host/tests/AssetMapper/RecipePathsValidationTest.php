<?php

declare(strict_types=1);

namespace App\Tests\AssetMapper;

use App\Kit\RecipePaths;
use App\Tests\AssetMapper\Support\ScratchKitFactory;
use PHPUnit\Framework\TestCase;
use Symfony\Component\Filesystem\Filesystem;

/**
 * Verifies PSR-4 autoload coverage for recipe PHP sources and RecipePaths::discover() fail-closed guards against stale
 * copies, invalid manifests, hidden entries, and symlinks.
 */
final class RecipePathsValidationTest extends TestCase
{
    public function testEveryRecipePhpSourceDirectoryIsAutoloadedInComposerJson(): void
    {
        $kitDir = realpath(\dirname(__DIR__, 3));
        self::assertIsString($kitDir);
        $mappedDirs = self::mappedComposerDirs($kitDir);

        foreach (glob($kitDir.'/*/manifest.json') ?: [] as $manifestPath) {
            /** @var array<string, mixed> $manifest */
            $manifest = json_decode((string) file_get_contents($manifestPath), true, flags: \JSON_THROW_ON_ERROR);
            $copyFiles = $manifest['copy-files'] ?? [];
            if (!\is_array($copyFiles)) {
                continue;
            }
            foreach ($copyFiles as $source => $destination) {
                if (!\is_string($source) || !\is_string($destination) || !str_starts_with(trim($destination, '/'), 'src')) {
                    continue;
                }
                $srcDir = realpath(\dirname($manifestPath).'/'.trim($source, '/'));
                self::assertIsString($srcDir);
                self::assertTrue(
                    self::isCoveredByAnyDir($srcDir, $mappedDirs),
                    \sprintf('Recipe "%s" ships PHP in "%s" but test-host/composer.json has no PSR-4 mapping covering it.', basename(\dirname($manifestPath)), $source),
                );
            }
        }
    }

    public function testRecipePathsRejectsStaleCopiedFilesAndInvalidManifests(): void
    {
        ScratchKitFactory::withScratchKit('uxor-recipe-paths', static function (Filesystem $fs, string $_root, string $kit, string $host): void {
            ScratchKitFactory::seedWidgetKit($fs, $kit, $host);

            // Clean discovery succeeds and ignores .gitkeep under templates/components/
            $paths = RecipePaths::discover($kit, $host);
            $templateDir = realpath($kit.'/widget/templates');
            self::assertIsString($templateDir);
            self::assertArrayHasKey($templateDir, $paths['twigPaths']);
            $assetDir = realpath($kit.'/widget/assets');
            self::assertIsString($assetDir);
            self::assertArrayHasKey($assetDir, $paths['assetPaths']);
            self::assertSame('', $paths['assetPaths'][$assetDir]);
            $controllerDir = realpath($kit.'/widget/assets/controllers');
            self::assertIsString($controllerDir);
            self::assertContains($controllerDir, $paths['controllerPaths']);

            // A stale copied template under test-host/ fails closed
            $fs->dumpFile($host.'/templates/components/Widget.html.twig', '<div />');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject stale copied template.',
                'Stale copied recipe files found under test-host/',
                'templates/components/Widget.html.twig',
            );
            $fs->remove($host.'/templates/components/Widget.html.twig');

            // A stale copied controller under test-host/ fails closed
            $fs->dumpFile($host.'/assets/controllers/uxor_widget_controller.js', 'export default class {}');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject stale copied controller.',
                'assets/controllers/uxor_widget_controller.js',
            );
            $fs->remove($host.'/assets/controllers/uxor_widget_controller.js');

            // Path traversal in copy-files fails closed
            $fs->dumpFile($kit.'/widget/manifest.json', '{"copy-files":{"../outside/":"templates/"}}');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject ".." in copy-files.',
                'must not contain ".."',
            );

            // Unsupported copy-files destination fails closed
            $fs->dumpFile($kit.'/widget/manifest.json', '{"copy-files":{"public/":"public/"}}');
            $fs->mkdir($kit.'/widget/public');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject unsupported destination.',
                'unsupported copy-files destination',
            );
        });
    }

    public function testRecipePathsRejectsHiddenEntriesAndSymlinksInsideMappedRecipeSourceDirs(): void
    {
        ScratchKitFactory::withScratchKit('uxor-hidden-symlink', static function (Filesystem $fs, string $root, string $kit, string $host): void {
            $outside = $root.'/outside';
            $fs->mkdir($outside);
            $fs->dumpFile($outside.'/secret.txt', 'outside');
            ScratchKitFactory::seedWidgetKit($fs, $kit, $host);

            // Baseline succeeds before mutations
            self::assertNotEmpty(RecipePaths::discover($kit, $host)['manifestFiles']);

            // Hidden dotdir inside templates/ fails closed
            $fs->dumpFile($kit.'/widget/templates/.hidden/OnlyInCheckout.html.twig', '<div />');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject hidden directory inside templates/.',
                'hidden entry',
                'templates/.hidden',
            );
            $fs->remove($kit.'/widget/templates/.hidden');

            // Hidden dotdir inside assets/ fails closed
            $fs->dumpFile($kit.'/widget/assets/.hidden/helper.js', 'export const x = 1;');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject hidden directory inside assets/.',
                'hidden entry',
                'assets/.hidden',
            );
            $fs->remove($kit.'/widget/assets/.hidden');

            // Hidden dotfile directly inside templates/ fails closed
            $fs->dumpFile($kit.'/widget/templates/.hidden-file.twig', '<div />');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject hidden file inside templates/.',
                'hidden entry',
                'templates/.hidden-file.twig',
            );
            $fs->remove($kit.'/widget/templates/.hidden-file.twig');

            // Symlink to a file inside templates/ fails closed
            self::assertTrue(symlink($kit.'/widget/templates/components/Widget.html.twig', $kit.'/widget/templates/components/Alias.html.twig'));
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject file symlink inside templates/.',
                'symlink',
                'templates/components/Alias.html.twig',
            );
            unlink($kit.'/widget/templates/components/Alias.html.twig');

            // Symlink to a directory inside assets/ fails closed
            self::assertTrue(symlink($outside, $kit.'/widget/assets/linked'));
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject directory symlink inside assets/.',
                'symlink',
                'assets/linked',
            );
            unlink($kit.'/widget/assets/linked');

            // Broken symlink inside assets/ fails closed
            self::assertTrue(symlink($root.'/does-not-exist.js', $kit.'/widget/assets/broken.js'));
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject broken symlink inside assets/.',
                'symlink',
                'assets/broken.js',
            );
            unlink($kit.'/widget/assets/broken.js');

            // Symlinked copy-files source root directory fails closed
            $fs->remove($kit.'/widget/templates');
            self::assertTrue(symlink($outside, $kit.'/widget/templates'));
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject symlinked copy-files source directory.',
                'symlink',
            );
            unlink($kit.'/widget/templates');
        });
    }

    public function testRecipePathsRejectsObsoleteLeftoverSyncedAssetsAndSymlinksInTestHost(): void
    {
        ScratchKitFactory::withScratchKit('uxor-stale-assets', static function (Filesystem $fs, string $root, string $kit, string $host): void {
            ScratchKitFactory::seedWidgetKit($fs, $kit, $host);

            // Populate all 5 native test-host-owned files in the shared asset directories
            $fs->dumpFile($host.'/assets/controllers/csrf_protection_controller.js', '// native');
            $fs->dumpFile($host.'/assets/controllers/dropzone_echo_controller.js', '// native');
            $fs->dumpFile($host.'/assets/styles/toolkit-fixtures.css', '/* native */');
            $fs->dumpFile($host.'/assets/styles/xor.css', '/* native */');
            $fs->dumpFile($host.'/assets/images/xor/logo.jpg', 'native');

            // Clean discovery succeeds with only the 5 native files present
            self::assertNotEmpty(RecipePaths::discover($kit, $host)['manifestFiles']);

            // Leftover obsolete controller from a removed/renamed recipe fails closed
            $fs->dumpFile($host.'/assets/controllers/uxor_removed_controller.js', 'export default class {}');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject obsolete leftover controller.',
                'Stale copied recipe files found under test-host/',
                'assets/controllers/uxor_removed_controller.js',
            );
            $fs->remove($host.'/assets/controllers/uxor_removed_controller.js');

            // Leftover obsolete stylesheet fails closed
            $fs->dumpFile($host.'/assets/styles/old_recipe.css', 'body {}');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject obsolete leftover style.',
                'assets/styles/old_recipe.css',
            );
            $fs->remove($host.'/assets/styles/old_recipe.css');

            // Leftover obsolete image fails closed
            $fs->dumpFile($host.'/assets/images/old_provider.png', 'png');
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject obsolete leftover image.',
                'assets/images/old_provider.png',
            );
            $fs->remove($host.'/assets/images/old_provider.png');

            // Upgraded-worktree leftover symlink (pointing to a recipe file or broken) fails closed
            self::assertTrue(symlink(
                $kit.'/widget/assets/controllers/uxor_widget_controller.js',
                $host.'/assets/controllers/uxor_legacy_link_controller.js',
            ));
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject leftover symlink in assets/controllers/.',
                'assets/controllers/uxor_legacy_link_controller.js',
            );
            unlink($host.'/assets/controllers/uxor_legacy_link_controller.js');

            // Even a broken symlink in assets/styles/ fails closed
            self::assertTrue(symlink($root.'/missing.css', $host.'/assets/styles/dangling.css'));
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject dangling symlink in assets/styles/.',
                'assets/styles/dangling.css',
            );
            unlink($host.'/assets/styles/dangling.css');

            // Replacing an allowlisted native path with a symlink also fails closed
            $fs->remove($host.'/assets/styles/xor.css');
            self::assertTrue(symlink($host.'/assets/styles/toolkit-fixtures.css', $host.'/assets/styles/xor.css'));
            ScratchKitFactory::assertDiscoverRejects(
                $kit,
                $host,
                'Expected RecipePaths::discover() to reject symlink even at an allowlisted asset path.',
                'assets/styles/xor.css',
            );
            unlink($host.'/assets/styles/xor.css');
        });
    }

    /**
     * @return list<string>
     */
    private static function mappedComposerDirs(string $kitDir): array
    {
        $composer = json_decode((string) file_get_contents($kitDir.'/test-host/composer.json'), true, flags: \JSON_THROW_ON_ERROR);
        self::assertIsArray($composer);
        $autoload = $composer['autoload'] ?? null;
        self::assertIsArray($autoload);
        /** @var array<string, string> $psr4 */
        $psr4 = $autoload['psr-4'] ?? [];
        $mappedDirs = [];
        foreach ($psr4 as $path) {
            $real = realpath($kitDir.'/test-host/'.$path);
            if (false !== $real) {
                $mappedDirs[] = $real;
            }
        }

        return $mappedDirs;
    }

    /**
     * @param list<string> $mappedDirs
     */
    private static function isCoveredByAnyDir(string $srcDir, array $mappedDirs): bool
    {
        foreach ($mappedDirs as $mappedDir) {
            if ($mappedDir === $srcDir || str_starts_with($mappedDir, $srcDir.'/')) {
                return true;
            }
        }

        return false;
    }
}
