<?php

declare(strict_types=1);

namespace App\Tests\AssetMapper;

use App\Kit\RecipePaths;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;
use Symfony\Component\AssetMapper\AssetMapperInterface;
use Symfony\Component\Filesystem\Filesystem;
use Symfony\UX\StimulusBundle\AssetMapper\ControllersMapGenerator;
use Twig\Environment;
use UXor\Kit\KitReader;

/**
 * Verifies that the test host loads every recipe's templates, assets, Stimulus controllers, and PHP sources directly
 * from the kit root (`../<recipe>/`) with zero copied files under `test-host/`, and that cross-recipe relative JS
 * imports resolve cleanly through `App\AssetMapper\RecipeAssetMapper`.
 */
final class DirectRecipeLoadingTest extends KernelTestCase
{
    public function testEveryRecipeTemplateAndAssetLoadsDirectlyFromTheKitRoot(): void
    {
        $kernel = self::bootKernel();
        $container = self::getContainer();

        /** @var KitReader $kit */
        $kit = $container->get(KitReader::class);
        /** @var Environment $twig */
        $twig = $container->get('twig');
        /** @var AssetMapperInterface $assetMapper */
        $assetMapper = $container->get(AssetMapperInterface::class);
        /** @var ControllersMapGenerator $controllers */
        $controllers = $container->get('stimulus.asset_mapper.controllers_map_generator');

        $projectDir = realpath($kernel->getProjectDir());
        self::assertIsString($projectDir);

        $controllerMap = $controllers->getControllersMap();
        $templateCount = 0;
        $assetCount = 0;
        $controllerCount = 0;

        foreach ($kit->getRecipes() as $recipe) {
            foreach ($recipe->getFiles() as $file) {
                $dest = str_replace('\\', '/', $file->destinationRelativePathName);
                $sourceReal = realpath($recipe->absolutePath.'/'.$file->sourceRelativePathName);
                self::assertIsString($sourceReal, \sprintf('Recipe "%s": missing source "%s".', $recipe->name, $file->sourceRelativePathName));

                // No copied recipe file should sit inside test-host/.
                self::assertFileDoesNotExist(
                    $projectDir.'/'.$dest,
                    \sprintf('Recipe "%s": "%s" must load directly from the kit, not from a copy under test-host/.', $recipe->name, $dest),
                );

                if (str_starts_with($dest, 'templates/')) {
                    $logicalTemplate = substr($dest, \strlen('templates/'));
                    self::assertTrue(
                        $twig->getLoader()->exists($logicalTemplate),
                        \sprintf('Twig loader could not resolve "%s" directly from recipe "%s".', $logicalTemplate, $recipe->name),
                    );
                    $resolvedSource = realpath($twig->getLoader()->getSourceContext($logicalTemplate)->getPath());
                    self::assertSame($sourceReal, $resolvedSource, \sprintf('Twig resolved "%s" to an unexpected file.', $logicalTemplate));
                    ++$templateCount;
                    continue;
                }

                if (str_starts_with($dest, 'assets/')) {
                    $logicalAsset = substr($dest, \strlen('assets/'));
                    $mapped = $assetMapper->getAsset($logicalAsset);
                    self::assertNotNull($mapped, \sprintf('AssetMapper could not resolve "%s" directly from recipe "%s".', $logicalAsset, $recipe->name));
                    self::assertSame($sourceReal, realpath($mapped->sourcePath), \sprintf('AssetMapper resolved "%s" to an unexpected file.', $logicalAsset));
                    ++$assetCount;

                    if (1 === preg_match('#^controllers/(.+)[-_]controller\.js$#', $logicalAsset, $match)) {
                        $stimulusName = str_replace(['_', '/'], ['-', '--'], $match[1]);
                        self::assertArrayHasKey(
                            $stimulusName,
                            $controllerMap,
                            \sprintf('StimulusBundle did not discover controller "%s" from recipe "%s".', $stimulusName, $recipe->name),
                        );
                        self::assertSame($sourceReal, realpath($controllerMap[$stimulusName]->asset->sourcePath));
                        ++$controllerCount;
                    }
                }
            }
        }

        self::assertGreaterThan(150, $templateCount);
        self::assertGreaterThan(40, $assetCount);
        self::assertGreaterThan(30, $controllerCount);
    }

    public function testCrossRecipeRelativeImportsResolveAcrossMappedDirectoriesAndRejectMissingOrEscapingPaths(): void
    {
        $kernel = self::bootKernel();
        /** @var AssetMapperInterface $assetMapper */
        $assetMapper = self::getContainer()->get(AssetMapperInterface::class);
        $kitDir = realpath(\dirname($kernel->getProjectDir()));
        self::assertIsString($kitDir);

        // Controller in modal/ importing ../lib/uxor-dialog.js from dialog/
        $modalController = $assetMapper->getAsset('controllers/uxor_modal_controller.js');
        self::assertNotNull($modalController);
        self::assertSame(
            file_get_contents($kitDir.'/modal/assets/controllers/uxor_modal_controller.js'),
            $modalController->content ?? file_get_contents($modalController->sourcePath),
            'Cross-recipe relative import must preserve exact controller bytes when public paths stay identical.',
        );
        $modalImports = array_map(static fn ($import): string => $import->assetLogicalPath, $modalController->getJavaScriptImports());
        self::assertContains('lib/uxor-dialog.js', $modalImports);

        // Library in dialog/ importing ./uxor-turbo.js from turbo/
        $dialogLib = $assetMapper->getAsset('lib/uxor-dialog.js');
        self::assertNotNull($dialogLib);
        $dialogImports = array_map(static fn ($import): string => $import->assetLogicalPath, $dialogLib->getJavaScriptImports());
        self::assertContains('lib/uxor-turbo.js', $dialogImports);

        // Direct source-path fallback for cross-recipe relative path
        $resolved = $assetMapper->getAssetFromSourcePath($kitDir.'/modal/assets/controllers/../lib/uxor-dialog.js');
        self::assertNotNull($resolved);
        self::assertSame('lib/uxor-dialog.js', $resolved->logicalPath);
        self::assertSame(realpath($kitDir.'/dialog/assets/lib/uxor-dialog.js'), realpath($resolved->sourcePath));

        // Missing import inside a mapped directory returns null (strict mode still catches missing files)
        self::assertNull($assetMapper->getAssetFromSourcePath($kitDir.'/modal/assets/lib/no-such-helper.js'));

        // Path escaping above the recipe's assets/ directory returns null
        self::assertNull($assetMapper->getAssetFromSourcePath($kitDir.'/modal/assets/../../manifest.json'));
    }

    public function testEveryRecipePhpSourceDirectoryIsAutoloadedInComposerJson(): void
    {
        $kitDir = realpath(\dirname(__DIR__, 3));
        self::assertIsString($kitDir);
        $composer = json_decode((string) file_get_contents($kitDir.'/test-host/composer.json'), true, flags: \JSON_THROW_ON_ERROR);
        self::assertIsArray($composer);
        /** @var array<string, string> $psr4 */
        $psr4 = $composer['autoload']['psr-4'] ?? [];
        $mappedDirs = [];
        foreach ($psr4 as $path) {
            $real = realpath($kitDir.'/test-host/'.$path);
            if (false !== $real) {
                $mappedDirs[] = $real;
            }
        }

        $manifests = glob($kitDir.'/*/manifest.json') ?: [];
        foreach ($manifests as $manifestPath) {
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
                $covered = false;
                foreach ($mappedDirs as $mappedDir) {
                    if ($mappedDir === $srcDir || str_starts_with($mappedDir, $srcDir.'/')) {
                        $covered = true;
                        break;
                    }
                }
                self::assertTrue(
                    $covered,
                    \sprintf('Recipe "%s" ships PHP in "%s" but test-host/composer.json has no PSR-4 mapping covering it.', basename(\dirname($manifestPath)), $source),
                );
            }
        }
    }

    public function testRecipePathsRejectsStaleCopiedFilesAndInvalidManifests(): void
    {
        $fs = new Filesystem();
        $root = sys_get_temp_dir().'/uxor-recipe-paths-'.bin2hex(random_bytes(8));

        try {
            $kit = $root.'/kit';
            $host = $kit.'/test-host';
            $fs->dumpFile($kit.'/manifest.json', '{}');
            $fs->mkdir([$host.'/assets/controllers', $host.'/templates/components']);
            $fs->dumpFile($host.'/templates/components/.gitkeep', '');
            $fs->dumpFile($kit.'/widget/manifest.json', '{"copy-files":{"templates/":"templates/","assets/":"assets/"}}');
            $fs->dumpFile($kit.'/widget/templates/components/Widget.html.twig', '<div />');
            $fs->dumpFile($kit.'/widget/assets/controllers/uxor_widget_controller.js', 'export default class {}');

            // Clean discovery succeeds and ignores .gitkeep under templates/components/
            $paths = RecipePaths::discover($kit, $host);
            self::assertArrayHasKey(realpath($kit.'/widget/templates'), $paths['twigPaths']);
            self::assertSame(['' => true], [($paths['assetPaths'][realpath($kit.'/widget/assets')] ?? null) => true]);
            self::assertContains(realpath($kit.'/widget/assets/controllers'), $paths['controllerPaths']);

            // A stale copied template under test-host/ fails closed
            $fs->dumpFile($host.'/templates/components/Widget.html.twig', '<div />');
            try {
                RecipePaths::discover($kit, $host);
                self::fail('Expected RecipePaths::discover() to reject stale copied template.');
            } catch (\LogicException $e) {
                self::assertStringContainsString('Stale copied recipe files found under test-host/', $e->getMessage());
                self::assertStringContainsString('templates/components/Widget.html.twig', $e->getMessage());
            }
            $fs->remove($host.'/templates/components/Widget.html.twig');

            // A stale copied controller under test-host/ fails closed
            $fs->dumpFile($host.'/assets/controllers/uxor_widget_controller.js', 'export default class {}');
            try {
                RecipePaths::discover($kit, $host);
                self::fail('Expected RecipePaths::discover() to reject stale copied controller.');
            } catch (\LogicException $e) {
                self::assertStringContainsString('assets/controllers/uxor_widget_controller.js', $e->getMessage());
            }
            $fs->remove($host.'/assets/controllers/uxor_widget_controller.js');

            // Path traversal in copy-files fails closed
            $fs->dumpFile($kit.'/widget/manifest.json', '{"copy-files":{"../outside/":"templates/"}}');
            try {
                RecipePaths::discover($kit, $host);
                self::fail('Expected RecipePaths::discover() to reject ".." in copy-files.');
            } catch (\LogicException $e) {
                self::assertStringContainsString('must not contain ".."', $e->getMessage());
            }

            // Unsupported copy-files destination fails closed
            $fs->dumpFile($kit.'/widget/manifest.json', '{"copy-files":{"public/":"public/"}}');
            $fs->mkdir($kit.'/widget/public');
            try {
                RecipePaths::discover($kit, $host);
                self::fail('Expected RecipePaths::discover() to reject unsupported destination.');
            } catch (\LogicException $e) {
                self::assertStringContainsString('unsupported copy-files destination', $e->getMessage());
            }
        } finally {
            $fs->remove($root);
        }
    }
}
