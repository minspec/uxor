<?php

declare(strict_types=1);

namespace UXor\Website\Tests;

use Opis\JsonSchema\Errors\ErrorFormatter;
use Opis\JsonSchema\Validator;
use PHPUnit\Framework\TestCase;
use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Process\Process;
use UXor\Kit\KitReader;
use UXor\Website\Context\ContextSnapshot;
use UXor\Website\Context\ReleaseSource;

final class ContextSnapshotTest extends TestCase
{
    private const REF = '9.8.7';
    private const COMMIT = '0123456789abcdef0123456789abcdef01234567';

    public function testTheKitProducesAReproducibleDataOnlySnapshot(): void
    {
        $root = \dirname(__DIR__, 2);
        $json = ContextSnapshot::build($root, self::REF, self::COMMIT);
        self::assertSame($json, ContextSnapshot::build($root, self::REF, self::COMMIT));
        $snapshot = json_decode($json, true, flags: JSON_THROW_ON_ERROR);
        $indexJson = $snapshot['files']['index.json'];
        $index = json_decode($indexJson, true, flags: JSON_THROW_ON_ERROR);
        self::assertConforms($json, 'kit-context-v1');
        self::assertConforms($indexJson, 'kit-context-index-v3');
        self::assertSame(self::COMMIT, $snapshot['commit']);
        self::assertSame(self::REF, $index['source']['ref']);
        self::assertSame(hash_file('sha256', $root.'/manifest.json'), $index['source']['manifest_sha256']);

        $reader = new KitReader($root);
        $components = $index['components'];
        self::assertSame(array_keys($reader->getRecipes()), array_keys($components));
        foreach ($reader->getRecipes() as $name => $recipe) {
            $item = $components[$name];
            self::assertSame(hash_file('sha256', $recipe->absolutePath.'/manifest.json'), $item['manifest_sha256']);
            self::assertSame(array_column($reader->getExamples($recipe), 'id'), array_column($item['examples'], 'id'));
            $sources = [];
            foreach ($recipe->getFiles() as $file) {
                $path = $name.'/'.$file->sourceRelativePathName;
                $sources[$path] = hash_file('sha256', $root.'/'.$path);
                self::assertContains($file->destinationRelativePathName, $item['files']);
            }
            ksort($sources);
            self::assertSame($sources, $item['source_files_sha256']);
            $markdown = $snapshot['files'][$index['documents'][$item['documentation']]['path']];
            self::assertStringContainsString('php bin/console ux:install '.$name.' --kit=https://github.com/minspec/uxor:'.self::REF, $markdown);
            self::assertStringNotContainsString('::: installation', $markdown);
            self::assertStringNotContainsString('::: api-reference', $markdown);
        }

        $paths = ['index.json'];
        foreach ($index['documents'] as $source => $document) {
            $paths[] = $document['path'];
            self::assertSame('docs/'.$source, $document['path']);
            self::assertSame(hash_file('sha256', $root.'/'.$source), $document['source_sha256']);
            self::assertSame(hash('sha256', $snapshot['files'][$document['path']]), $document['sha256']);
        }
        self::assertEqualsCanonicalizing($paths, array_keys($snapshot['files']));
        foreach (['LICENSE', 'NOTICE'] as $name) {
            self::assertSame(file_get_contents($root.'/'.$name), $snapshot['files']['docs/'.$name]);
        }

        $block = $components['settings-api-tokens'];
        self::assertTrue($block['interactive']);
        self::assertFalse($block['interaction']['ships_controller']);
        self::assertContains('copy-button', $block['interaction']['delegated_interactive_recipes']);
        self::assertContains('settings-api-tokens', $components['turbo']['used_in_blocks']);
        self::assertContains('turbo', $components['turbo']['interaction']['capabilities']);
        self::assertContains('symfony/framework-bundle:^8.2', $block['resolved_dependencies']['composer']);
        self::assertContains('chart.js', $components['chart']['resolved_dependencies']['importmap']);
        self::assertNotEmpty($components['copy-button']['interaction']['controller_docs']['uxor-copy-button']['actions']);
        $live = $components['data-table-live'];
        self::assertSame([], $live['twig_components']);
        self::assertContains('selectedIds', array_column($live['app_templates'][0]['props'], 'name'));
    }

    public function testSchemasRejectAnUnexpectedFileOrInvalidSourceHash(): void
    {
        $validator = new Validator();
        $snapshot = json_decode(ContextSnapshot::build(\dirname(__DIR__, 2), self::REF, self::COMMIT), flags: JSON_THROW_ON_ERROR);
        $snapshot->files->{'docs/../run.php'} = 'unexpected';
        self::assertFalse($validator->validate($snapshot, self::schema('kit-context-v1'))->isValid());
        $index = json_decode($snapshot->files->{'index.json'}, flags: JSON_THROW_ON_ERROR);
        $index->components->modal->manifest_sha256 = 'bad';
        self::assertFalse($validator->validate($index, self::schema('kit-context-index-v3'))->isValid());
    }

    public function testReleaseSourceUsesTheTaggedBytesAndRejectsAMovedTag(): void
    {
        $fs = new Filesystem();
        $dir = sys_get_temp_dir().'/uxor-test-'.bin2hex(random_bytes(8));
        $fs->mkdir($dir);
        try {
            $git = static fn (string ...$args): string => trim((new Process([
                'git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                '-c', 'commit.gpgSign=false', '-c', 'tag.gpgSign=false', '-c', 'core.hooksPath=/dev/null', ...$args,
            ], $dir))->mustRun()->getOutput());
            $git('init', '-q');
            $fs->dumpFile($dir.'/.gitattributes', "README.md export-ignore text eol=crlf\n");
            $fs->dumpFile($dir.'/README.md', "released\n");
            $git('add', 'README.md', '.gitattributes');
            $git('commit', '-qm', 'fixture');
            $git('tag', self::REF);
            $commit = $git('rev-parse', 'HEAD');
            $fs->dumpFile($dir.'/README.md', 'next');
            $fs->dumpFile($dir.'/extra', 'untracked');
            $git('commit', '-qam', 'next');
            $source = new ReleaseSource($dir);
            $source->extract(self::REF, $commit, $dir.'/copy');
            self::assertSame("released\n", $fs->readFile($dir.'/copy/README.md'));
            self::assertFileDoesNotExist($dir.'/copy/extra');
            self::assertSame('next', $fs->readFile($dir.'/README.md'));
            $git('tag', '-f', self::REF);
            $this->expectException(\RuntimeException::class);
            $this->expectExceptionMessage('does not match');
            $source->extract(self::REF, $commit, $dir.'/other');
        } finally {
            $fs->remove($dir);
        }
    }

    private static function schema(string $name): object
    {
        return json_decode((new Filesystem())->readFile(\dirname(__DIR__, 2).'/config/tools/'.$name.'.schema.json'), flags: JSON_THROW_ON_ERROR);
    }

    private static function assertConforms(string $json, string $name): void
    {
        $result = (new Validator())->validate(json_decode($json, flags: JSON_THROW_ON_ERROR), self::schema($name));
        self::assertTrue($result->isValid(), $result->isValid() ? '' : json_encode((new ErrorFormatter())->format($result->error()), JSON_THROW_ON_ERROR));
    }
}
