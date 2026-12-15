<?php

declare(strict_types=1);

namespace App\Tests\AssetMapper;

use App\Tests\AssetMapper\Support\ScratchKitFactory;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;
use Symfony\Component\AssetMapper\AssetMapperInterface;
use Symfony\Component\Config\Resource\FileResource;
use Symfony\Component\Filesystem\Filesystem;
use Symfony\UX\StimulusBundle\AssetMapper\ControllersMapGenerator;
use Twig\Environment;
use UXor\Kit\KitReader;

/**
 * Verifies that the test host loads every recipe's templates, assets, and Stimulus controllers directly from the kit
 * root (`../<recipe>/`) with zero copied files under `test-host/`, that cross-recipe relative JS imports resolve
 * cleanly through `App\AssetMapper\RecipeAssetMapper`, and that recipe manifests invalidate container freshness.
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

    public function testUxorRecipesConfigRegistersFileResourceForEveryRecipeManifestAndInvalidatesOnMtimeChange(): void
    {
        $realProjectDir = realpath(\dirname(__DIR__, 2));
        self::assertIsString($realProjectDir);
        $realKitDir = realpath(\dirname($realProjectDir));
        self::assertIsString($realKitDir);

        $realFileResources = ScratchKitFactory::fileResources(ScratchKitFactory::loadUxorRecipesConfig($realProjectDir));
        $manifests = glob($realKitDir.'/*/manifest.json') ?: [];
        self::assertGreaterThan(80, \count($manifests));
        foreach ($manifests as $manifestPath) {
            $resolvedManifest = realpath($manifestPath);
            self::assertIsString($resolvedManifest);
            self::assertArrayHasKey(
                $resolvedManifest,
                $realFileResources,
                \sprintf('Expected uxor_recipes.php to register a FileResource for "%s".', $resolvedManifest),
            );
        }

        // Modifying an existing recipe manifest's mtime must invalidate its FileResource::isFresh().
        ScratchKitFactory::withScratchKit('uxor-manifest-freshness', static function (Filesystem $fs, string $_root, string $kit, string $host): void {
            $fs->dumpFile($kit.'/manifest.json', '{}');
            $fs->mkdir([$host.'/assets/controllers', $host.'/templates/components']);
            $manifestPath = $kit.'/widget/manifest.json';
            $fs->dumpFile($manifestPath, '{"copy-files":{"templates/":"templates/"}}');
            $fs->dumpFile($kit.'/widget/templates/components/Widget.html.twig', '<div />');

            $baseTime = time() - 60;
            self::assertTrue(touch($manifestPath, $baseTime));
            clearstatcache(true, $manifestPath);

            $resolvedManifest = realpath($manifestPath);
            self::assertIsString($resolvedManifest);
            $manifestResource = ScratchKitFactory::fileResources(ScratchKitFactory::loadUxorRecipesConfig($host))[$resolvedManifest] ?? null;

            self::assertInstanceOf(FileResource::class, $manifestResource);
            self::assertTrue($manifestResource->isFresh($baseTime + 10));

            $fs->dumpFile($manifestPath, '{"copy-files":{"templates/":"templates/","assets/":"assets/"}}');
            self::assertTrue(touch($manifestPath, $baseTime + 20));
            clearstatcache(true, $manifestPath);

            self::assertFalse($manifestResource->isFresh($baseTime + 10));
        });
    }
}
