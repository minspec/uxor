<?php

declare(strict_types=1);

namespace App\Tests\AssetMapper\Support;

use App\Kit\RecipePaths;
use PHPUnit\Framework\Assert;
use Symfony\Component\Config\FileLocator;
use Symfony\Component\Config\Resource\FileResource;
use Symfony\Component\DependencyInjection\ContainerBuilder;
use Symfony\Component\DependencyInjection\Extension\Extension;
use Symfony\Component\DependencyInjection\Loader\PhpFileLoader;
use Symfony\Component\Filesystem\Filesystem;

final class ScratchKitFactory
{
    /**
     * @param callable(Filesystem, string, string, string): void $callback
     */
    public static function withScratchKit(string $prefix, callable $callback): void
    {
        $fs = new Filesystem();
        $root = sys_get_temp_dir().'/'.$prefix.'-'.bin2hex(random_bytes(8));

        try {
            $kit = $root.'/kit';
            $host = $kit.'/test-host';
            $callback($fs, $root, $kit, $host);
        } finally {
            $fs->remove($root);
        }
    }

    public static function seedWidgetKit(Filesystem $fs, string $kit, string $host): void
    {
        $fs->dumpFile($kit.'/manifest.json', '{}');
        $fs->mkdir([$host.'/assets/controllers', $host.'/templates/components']);
        $fs->dumpFile($host.'/templates/components/.gitkeep', '');
        $fs->dumpFile($kit.'/widget/manifest.json', '{"copy-files":{"templates/":"templates/","assets/":"assets/"}}');
        $fs->dumpFile($kit.'/widget/templates/components/Widget.html.twig', '<div />');
        $fs->dumpFile($kit.'/widget/assets/controllers/uxor_widget_controller.js', 'export default class {}');
    }

    public static function assertDiscoverRejects(string $kit, string $host, string $failureMessage, string ...$expectedSubstrings): void
    {
        try {
            RecipePaths::discover($kit, $host);
            Assert::fail($failureMessage);
        } catch (\LogicException $e) {
            foreach ($expectedSubstrings as $substring) {
                Assert::assertStringContainsString($substring, $e->getMessage());
            }
        }
    }

    public static function loadUxorRecipesConfig(string $projectDir): ContainerBuilder
    {
        $builder = new ContainerBuilder();
        $builder->setParameter('kernel.project_dir', $projectDir);
        foreach (['twig', 'framework', 'stimulus'] as $alias) {
            $builder->registerExtension(new class($alias) extends Extension {
                public function __construct(private readonly string $alias)
                {
                }

                public function getAlias(): string
                {
                    return $this->alias;
                }

                /**
                 * @param array<array<mixed>> $configs
                 */
                public function load(array $configs, ContainerBuilder $container): void
                {
                }
            });
        }

        $loader = new PhpFileLoader($builder, new FileLocator(\dirname(__DIR__, 3).'/config/packages'));
        $loader->load('uxor_recipes.php');

        return $builder;
    }

    /**
     * @return array<string, FileResource>
     */
    public static function fileResources(ContainerBuilder $builder): array
    {
        $resources = [];
        foreach ($builder->getResources() as $resource) {
            if ($resource instanceof FileResource) {
                $resources[$resource->getResource()] = $resource;
            }
        }

        return $resources;
    }
}
