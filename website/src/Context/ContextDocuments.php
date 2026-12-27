<?php

declare(strict_types=1);

namespace UXor\Website\Context;

use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Filesystem\Path;
use Symfony\UX\Toolkit\Component\ComponentDocParser;
use Symfony\UX\Toolkit\Doc\RecipeDocRenderer;
use Twig\Environment;
use Twig\Loader\FilesystemLoader;
use Twig\TwigTest;
use UXor\Kit\KitReader;
use UXor\Website\DocMarkup;
use UXor\Website\RecipeDocs;

/** Offline Markdown keeps the kit's directory layout so cross-references work without a website. */
final readonly class ContextDocuments
{
    private const GUIDES = [
        'README.md',
        'INSTALL.md',
        'FOR-AGENTS.md',
        'docs/GUIDE.md',
        'docs/APPLICATION-TESTING.md',
        'docs/RECIPES.md',
        'docs/PROJECT-AGENTS-SNIPPET.md',
        'LICENSE',
        'NOTICE',
    ];

    public function __construct(
        private string $root,
        private KitReader $reader,
        private string $ref,
    ) {
    }

    /**
     * @param array<string, array<string, mixed>> $components Recipe metadata keyed by name
     * @return array<string, string> Markdown and attribution text keyed by source path
     */
    public function documents(array $components): array
    {
        $files = new Filesystem();
        $documents = [];
        foreach (self::GUIDES as $path) {
            $documents[$path] = $files->readFile(Path::join($this->root, $path));
        }

        // The build's own templates render data from the selected checkout.
        $loader = new FilesystemLoader();
        $loader->addPath(__DIR__.'/../../templates/toolkit', 'UXToolkit');
        $twig = new Environment($loader, ['strict_variables' => true, 'autoescape' => false]);
        $twig->addTest(new TwigTest('utf8', static fn (string $value): bool => mb_check_encoding($value, 'UTF-8')));
        $twig->addGlobal('ref', $this->ref);
        $twig->addGlobal('context_app_templates', array_map(
            static fn (array $recipe): array => array_column($recipe['app_templates'] ?? [], null, 'template'),
            $components,
        ));
        $renderer = new RecipeDocRenderer($twig, new ComponentDocParser());
        foreach ($this->reader->getRecipes() as $recipe) {
            if (null === $recipe->doc) {
                throw new \RuntimeException('Missing recipe README for '.$recipe->name);
            }
            $documents[$recipe->name.'/README.md'] = $renderer->renderAsMarkdown($this->reader->getKit(), RecipeDocs::withoutSourceNote($recipe));
        }

        ksort($documents, SORT_STRING);
        foreach ($documents as $path => $body) {
            if (str_ends_with($path, '.md')) {
                $documents[$path] = $this->markdown($path, $body, $documents);
            }
        }

        return $documents;
    }

    /** @param array<string, string> $documents */
    private function markdown(string $path, string $body, array $documents): string
    {
        // The marked passages point to the latest website indexes, which can describe a different release.
        $parts = explode('<!-- bundle:omit:start -->', $body);
        $body = array_shift($parts);
        foreach ($parts as $part) {
            $section = explode('<!-- bundle:omit:end -->', $part, 2);
            if (!isset($section[1])) {
                throw new \RuntimeException('Unclosed bundle omission in '.$path);
            }
            $body .= $section[1];
        }

        $repository = rtrim($this->reader->getManifest()->homepage, '/');
        $body = str_replace($repository.':<version>', $repository.':'.$this->ref, $body);
        // Repin the revision token in entry-guide URLs, including the README's dashboard image.
        $raw = str_replace('https://github.com/', 'https://raw.githubusercontent.com/', $repository);
        foreach ([$repository.'/blob/', $repository.'/tree/', $raw.'/'] as $prefix) {
            $body = preg_replace('~'.preg_quote($prefix, '~').'\K(?:main|master|dev|HEAD|\d+\.\d+\.\d+)(?=/)~', $this->ref, $body)
                ?? throw new \RuntimeException('Cannot pin repository links in '.$path);
        }
        $dir = \dirname($path);

        return DocMarkup::resolveMarkdownLinks($body, $dir, function (string $target) use ($documents, $dir, $repository): string {
            if (isset($documents[$target])) {
                return Path::makeRelative($target, $dir);
            }
            $file = Path::join($this->root, $target);
            if (!file_exists($file)) {
                throw new \RuntimeException('Missing kit documentation link target: '.$target);
            }

            return $repository.(is_dir($file) ? '/tree/' : '/blob/').$this->ref.'/'.$target;
        }, $repository.'/blob/');
    }
}
