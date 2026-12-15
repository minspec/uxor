<?php

namespace App\Command;

use App\AssetMapper\CompiledAssets;
use Symfony\Component\AssetMapper\ImportMap\ImportMapGenerator;
use Symfony\Component\Console\Attribute\Argument;
use Symfony\Component\Console\Attribute\AsCommand;
use Symfony\Component\Console\Attribute\Option;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Style\SymfonyStyle;
use Symfony\Component\DependencyInjection\Attribute\Autowire;
use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpKernel\HttpKernelInterface;
use Symfony\Component\HttpKernel\TerminableInterface;
use Symfony\Contracts\Service\ResetInterface;
use UXor\Kit\KitReader;

/**
 * Renders the kit previews with Symfony. The documentation website links to these runtime
 * exports and builds its own pages and assets separately.
 */
#[AsCommand('app:export-static', description: 'Export recipe previews and their compiled assets')]
final class ExportStaticCommand
{
    public function __construct(
        private readonly KitReader $kit,
        #[Autowire(service: 'asset_mapper.importmap.generator')]
        private readonly ImportMapGenerator $importMap,
        #[Autowire(service: 'http_kernel')]
        private readonly HttpKernelInterface $httpKernel,
        #[Autowire(service: 'services_resetter')]
        private readonly ResetInterface $servicesResetter,
        #[Autowire('%kernel.project_dir%')]
        private readonly string $projectDir,
    ) {
    }

    public function __invoke(
        SymfonyStyle $io,
        #[Argument(description: 'Output directory for preview/ and assets/')]
        string $dir,
        #[Option(description: 'The path the site is served under, e.g. /uxor')]
        string $basePath = '',
    ): int {
        $basePath = rtrim($basePath, '/');
        $validation = StaticExportValidator::validate($dir, $basePath, $this->projectDir);
        if (null !== $validation['error'] || null === $validation['dir']) {
            $io->error($validation['error'] ?? 'Invalid export directory.');

            return $validation['exitCode'];
        }

        $targetDir = $validation['dir'];
        $public = $this->projectDir.'/public';
        $filesystem = new Filesystem();
        foreach (CompiledAssets::paths($filesystem, $public, $this->importMap) as $path) {
            $filesystem->copy($public.$path, $targetDir.$path);
        }

        $pages = 0;
        foreach ($this->getPaths() as $path => $file) {
            $filesystem->dumpFile($targetDir.'/'.$file, $this->render($basePath, $path));
            ++$pages;
        }
        $io->success(\sprintf('%d pages and the compiled assets written to %s.', $pages, $targetDir));

        return Command::SUCCESS;
    }

    /**
     * A page as the static copy saves it: its preview links per theme, without Live's controller, and its asset URLs
     * under the base path.
     */
    public static function rewrite(string $html, string $basePath, string $path): string
    {
        return StaticExportRewriter::rewrite($html, $basePath, $path);
    }

    /**
     * @return iterable<string, string> each path to request, and the file to save it as
     */
    private function getPaths(): iterable
    {
        foreach ($this->kit->getRecipes() as $recipe) {
            foreach ($this->kit->getExamples($recipe) as $example) {
                foreach (['light', 'dark'] as $theme) {
                    $preview = \sprintf('preview/%s/%s', $recipe->name, $example['id']);
                    yield '/'.$preview.'?theme='.$theme => $preview.'/'.$theme.'/index.html';
                }
            }
        }
    }

    private function render(string $basePath, string $path): string
    {
        $request = Request::create($basePath.$path, 'GET', server: [
            'SCRIPT_NAME' => $basePath.'/index.php',
            'SCRIPT_FILENAME' => $this->projectDir.'/public/index.php',
        ]);

        $response = $this->httpKernel->handle($request);
        if ($this->httpKernel instanceof TerminableInterface) {
            $this->httpKernel->terminate($request, $response);
        }
        $this->servicesResetter->reset();

        $status = $response->getStatusCode();
        if (200 !== $status) {
            throw new \RuntimeException(\sprintf('%s answered %d.', $path, $status));
        }

        return self::rewrite((string) $response->getContent(), $basePath, $path);
    }
}
