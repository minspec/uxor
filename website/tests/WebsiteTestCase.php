<?php

namespace UXor\Website\Tests;

use PHPUnit\Framework\TestCase;
use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Finder\Finder;
use UXor\Kit\KitReader;
use UXor\Website\Website;

require_once dirname(__DIR__).'/vendor/autoload.php';

abstract class WebsiteTestCase extends TestCase
{
    protected const SITE = 'https://minspec.github.io/uxor';
    protected const RELEASE = '0.4.0';
    protected const LASTMOD = '2026-12-04';
    protected const FIXTURE_GUIDES = [
        'nested-start' => ['section' => 'Fixture guides', 'file' => 'handbook/nested/start.md', 'title' => 'First steps', 'description' => 'Get started in an application.'],
        'nested-detail' => ['section' => 'Fixture guides', 'file' => 'handbook/nested/detail.md', 'title' => 'Further reading & FAQs', 'description' => 'Compare "debug" output for <draft> & release builds.'],
    ];
    private static ?string $work = null;

    /** @return array<string, array{section: string, file: string, title: string, description: string, audience?: string}> */
    protected static function guides(): array
    {
        static $guides = null;
        if (null !== $guides) {
            return $guides;
        }
        /** @var array<string, array{section: string, file: string, title: string, description: string, audience?: string}> $real */
        $real = json_decode((string) file_get_contents(dirname(__DIR__).'/resources/guides.json'), true, flags: \JSON_THROW_ON_ERROR);

        return $guides = $real + self::FIXTURE_GUIDES;
    }

    /** Exercise publishing with the real recipes, real guides, and synthetic nested-link / duplicate-snippet fixtures. */
    protected static function source(): string
    {
        if (null !== self::$work) {
            return self::$work.'/source';
        }
        $repository = dirname(__DIR__, 2);
        $fs = new Filesystem();
        self::$work = sys_get_temp_dir().'/uxor-website-'.bin2hex(random_bytes(8));
        $temporary = self::$work;
        register_shutdown_function(static fn () => $fs->remove($temporary));
        $root = $temporary.'/source';
        $fs->mkdir($root);
        foreach ([
            'manifest.json',
            'INSTALL.md',
            'CHANGELOG.md',
            'CONTRIBUTING.md',
            'llms.txt',
            'docs/GUIDE.md',
            'docs/APPLICATION-TESTING.md',
            'docs/CI.md',
            'docs/TESTING.md',
            'docs/AGENT-ASSURANCE.md',
            'config/project/project.json',
            'config/project/companions.json',
            'config/project/ontology.json',
            'config/website/site.json',
        ] as $file) {
            $fs->copy($repository.'/'.$file, $root.'/'.$file);
        }
        foreach (glob($repository.'/*/manifest.json') as $manifest) {
            $recipe = dirname($manifest);
            $fs->mirror($recipe, $root.'/'.basename($recipe), (new Finder())->in($recipe)->exclude('tests'));
        }
        $fs->dumpFile($root.'/duplicate-snippets/manifest.json', '{"type":"component","name":"Duplicate snippets"}');
        $fs->copy(__DIR__.'/fixtures/duplicate-snippets.md', $root.'/duplicate-snippets/README.md');
        $catalogPath = '/website/resources/recipe-categories.json';
        $categories = json_decode($fs->readFile($repository.$catalogPath), true, flags: \JSON_THROW_ON_ERROR);
        $categories[] = ['title' => 'Test fixtures', 'recipes' => ['duplicate-snippets']];
        $fs->dumpFile($root.$catalogPath, json_encode($categories, JSON_THROW_ON_ERROR));
        $fs->dumpFile($root.'/website/resources/guides.json', json_encode(self::guides(), JSON_THROW_ON_ERROR));
        $fs->dumpFile($root.'/handbook/nested/start.md', "# First steps\n\nRead [Details](detail.md#local-tools) and [Install](../../INSTALL.md).\n");
        $fs->dumpFile($root.'/handbook/nested/detail.md', "# Further reading\n\n## Local tools\n\nSee [First steps](start.md).\n\n## *Repeated* heading\n\n### Short example\n\n```md\n## A code sample\n```\n\n## Repeated heading\n");

        // Append the synthetic recipe to the copied llms.txt; the two synthetic nested guides stay absent to test
        // Website::llms()'s branch safeguard for guides added after a frozen release index.
        $llms = $fs->readFile($root.'/llms.txt');
        $llms .= "\n- [duplicate-snippets](https://raw.githubusercontent.com/minspec/uxor/0.3.8/duplicate-snippets/README.md): Fixture.\n";
        $fs->dumpFile($root.'/llms.txt', $llms);

        // Exercise a Windows checkout through the actual Markdown renderer and the runtime's preview catalog.
        $readme = $root.'/duplicate-snippets/README.md';
        $fs->dumpFile($readme, preg_replace('/\r?\n/', "\r\n", $fs->readFile($readme)));

        return $root;
    }

    protected static function kit(): KitReader
    {
        static $kit;

        return $kit ??= new KitReader(self::source());
    }

    protected static function page(string $file, ?string $release = self::RELEASE, string $branch = 'main', ?string $commit = 'abc1234def'): string
    {
        static $built = [];
        $source = self::source();
        $key = ($release ?? 'branch').'-'.$branch.'-'.($commit ?? 'unversioned');
        $output = self::$work.'/'.$key;
        if (!isset($built[$key])) {
            (new Website($source, '/uxor', self::SITE, $release, $branch, $commit, '0.3.7', self::LASTMOD))->build($output);
            $built[$key] = true;
        }
        self::assertFileExists($output.'/'.$file);
        $content = file_get_contents($output.'/'.$file);
        self::assertIsString($content);

        return $content;
    }

    protected static function recipeHtml(string $name): string
    {
        return self::page('r/'.$name.'/index.html');
    }
}
