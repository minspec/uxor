<?php

declare(strict_types=1);

namespace App\Tests\Command;

use App\Command\ExportStaticCommand;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\Attributes\RunInSeparateProcess;
use PHPUnit\Framework\Attributes\TestWith;
use PHPUnit\Framework\TestCase;
use Symfony\Component\AssetMapper\ImportMap\ImportMapGenerator;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Input\ArrayInput;
use Symfony\Component\Console\Output\BufferedOutput;
use Symfony\Component\Console\Style\SymfonyStyle;
use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\HttpKernel\HttpKernelInterface;
use Symfony\Contracts\Service\ResetInterface;
use UXor\Kit\KitReader;

final class ExportStaticAssetsTest extends TestCase
{
    private Filesystem $files;
    private string $root;
    private string $assets;
    private string $output;
    private BufferedOutput $console;
    private SymfonyStyle $io;
    private ExportStaticCommand $export;

    protected function setUp(): void
    {
        $this->files = new Filesystem();
        $this->root = sys_get_temp_dir().'/uxor-export-'.bin2hex(random_bytes(8));
        $this->assets = $this->root.'/app/public/assets';
        $this->output = $this->root.'/output';

        $source = \dirname(__DIR__, levels: 3);
        foreach (['manifest.json', 'button/manifest.json', 'button/README.md'] as $file) {
            $this->files->copy($source.'/'.$file, $this->root.'/kit/'.$file);
        }
        $this->files->dumpFile($this->assets.'/manifest.json', '{"styles/app.css":"/assets/styles/app-current.css"}');
        $this->files->dumpFile($this->assets.'/styles/app-current.css', 'body {}');
        $this->files->dumpFile($this->assets.'/importmap.json', '{}');
        $this->files->dumpFile($this->assets.'/entrypoint.app.json', '[]');

        $this->console = new BufferedOutput();
        $this->io = new SymfonyStyle(new ArrayInput([]), $this->console);
        $imports = self::createStub(ImportMapGenerator::class);
        $imports->method('getEntrypointNames')->willReturn(['app']);
        $kernel = self::createStub(HttpKernelInterface::class);
        $kernel->method('handle')->willReturn(new Response('<html><body></body></html>'));
        $this->export = new ExportStaticCommand(
            new KitReader($this->root.'/kit'),
            $imports,
            $kernel,
            self::createStub(ResetInterface::class),
            $this->root.'/app',
        );
    }

    protected function tearDown(): void
    {
        $this->files->remove($this->root);
    }

    public function testAWarmBuildPublishesOnlyTheAssetsAndEntrypointsOfTheCurrentCompile(): void
    {
        $this->files->dumpFile($this->assets.'/styles/retired-website.css', 'retired');
        $this->files->dumpFile($this->assets.'/entrypoint.retired.json', 'retired');
        $this->files->dumpFile($this->output.'/website-assets/site.css', 'website');

        self::assertSame(Command::SUCCESS, ($this->export)($this->io, $this->output));
        foreach (['styles/app-current.css', 'manifest.json', 'entrypoint.app.json', 'importmap.json'] as $file) {
            self::assertFileEquals($this->assets.'/'.$file, $this->output.'/assets/'.$file);
        }
        self::assertFileDoesNotExist($this->output.'/assets/styles/retired-website.css');
        self::assertFileDoesNotExist($this->output.'/assets/entrypoint.retired.json');
        self::assertSame('website', $this->files->readFile($this->output.'/website-assets/site.css'));
    }

    public function testTheExportWritesOnlyTheAssetsAndThePreviews(): void
    {
        self::assertSame(Command::SUCCESS, ($this->export)($this->io, $this->output));
        $written = scandir($this->output);
        self::assertIsArray($written);
        self::assertSame(['assets', 'preview'], array_values(array_diff($written, ['.', '..'])));
    }

    public function testAnEmptyCompileCopiesOnlyItsMetadata(): void
    {
        $this->files->dumpFile($this->assets.'/manifest.json', '[]');

        self::assertSame(Command::SUCCESS, ($this->export)($this->io, $this->output));
        self::assertFileDoesNotExist($this->output.'/assets/styles/app-current.css');
        self::assertFileEquals($this->assets.'/manifest.json', $this->output.'/assets/manifest.json');
    }

    /** @return iterable<string, array{string, string}> */
    public static function invalidManifests(): iterable
    {
        yield 'invalid JSON' => ['{', 'manifest.json'];
        yield 'null' => ['null', 'manifest.json'];
        yield 'string' => ['"/assets/styles/app-current.css"', 'manifest.json'];
        yield 'boolean' => ['true', 'manifest.json'];
        yield 'number' => ['42', 'manifest.json'];
        yield 'number as first path' => ['{"bad.js":42}', 'bad.js'];

        // A failure after a valid entry must leave the staging directory ready to retry.
        $prefix = '{"styles/app.css":"/assets/styles/app-current.css","bad.js":';
        yield 'nested object' => [$prefix.'{}}', 'bad.js'];
        yield 'nested array' => [$prefix.'[]}', 'bad.js'];
        yield 'null path' => [$prefix.'null}', 'bad.js'];
        yield 'number path' => [$prefix.'42}', 'bad.js'];
        yield 'empty path' => [$prefix.'""}', 'bad.js'];
        yield 'relative path' => [$prefix.'"styles/app-current.css"}', 'outside /assets/'];
        yield 'outside the asset directory' => [$prefix.'"/assets/../app.js"}', 'outside /assets/'];
        yield 'missing file' => [$prefix.'"/assets/missing.js"}', 'missing.js'];
    }

    #[DataProvider('invalidManifests')]
    public function testInvalidManifestsFailBeforeAnyCopy(string $manifest, string $reason): void
    {
        $this->files->dumpFile($this->assets.'/manifest.json', $manifest);
        $this->assertRejectedBeforeCopy($reason);
    }

    #[TestWith(['importmap.json', '{'])]
    #[TestWith(['entrypoint.app.json', '['])]
    #[TestWith(['importmap.json', 'null'])]
    #[TestWith(['entrypoint.app.json', '"app"'])]
    public function testInvalidMetadataLeavesTheOutputReadyForRetry(string $file, string $invalid): void
    {
        $path = $this->assets.'/'.$file;
        $valid = $this->files->readFile($path);
        $this->files->dumpFile($path, $invalid);
        $this->assertRejectedBeforeCopy($file);

        $this->files->dumpFile($path, $valid);
        self::assertSame(Command::SUCCESS, ($this->export)($this->io, $this->output));
        self::assertFileEquals($path, $this->output.'/assets/'.$file);
    }

    public function testMissingEntrypointMetadataFailsBeforeAnyCopy(): void
    {
        $this->files->remove($this->assets.'/entrypoint.app.json');
        $this->assertRejectedBeforeCopy('entrypoint.app.json');
    }

    #[RunInSeparateProcess]
    public function testARelativeOutputRequiresAWorkingDirectory(): void
    {
        if ('\\' === \DIRECTORY_SEPARATOR) {
            self::markTestSkipped('Windows does not allow removing the working directory.');
        }
        $original = getcwd();
        self::assertIsString($original);
        $temporary = $this->root.'/cwd';
        $this->files->mkdir($temporary);
        try {
            self::assertTrue(chdir($temporary));
            self::assertTrue(rmdir($temporary));
            self::assertFalse(getcwd());
            self::assertSame(Command::FAILURE, ($this->export)($this->io, dir: 'output'));
        } finally {
            chdir($original);
        }
    }

    private function assertRejectedBeforeCopy(string $reason): void
    {
        try {
            ($this->export)($this->io, $this->output);
            self::fail('The export accepted an invalid compile.');
        } catch (\UnexpectedValueException $exception) {
            self::assertStringContainsString($reason, $exception->getMessage());
        }
        self::assertStringNotContainsString('pages and the compiled assets written', $this->console->fetch());
        self::assertDirectoryDoesNotExist($this->output);
    }
}
