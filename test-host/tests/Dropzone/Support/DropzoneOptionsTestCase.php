<?php

declare(strict_types=1);

namespace App\Tests\Dropzone\Support;

use App\Tests\Support\HostServices;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;
use Symfony\Component\DomCrawler\Crawler;
use Symfony\Component\Form\FormInterface;
use Symfony\Component\HttpFoundation\File\UploadedFile;
use Symfony\UX\Dropzone\Form\DropzoneType;
use Symfony\UX\TwigComponent\Test\InteractsWithTwigComponents;
use Twig\Loader\ChainLoader;
use Twig\Loader\FilesystemLoader;

abstract class DropzoneOptionsTestCase extends KernelTestCase
{
    use HostServices;
    use InteractsWithTwigComponents;

    protected const CONTROLLER = '[data-controller~="symfony--ux-dropzone--dropzone"]';
    protected const MAX_FILES = 'data-symfony--ux-dropzone--dropzone-max-files-value';
    protected const TEMPLATE = 'template[data-symfony--ux-dropzone--dropzone-target="previewItemTemplate"]';

    /** @var list<string> */
    private array $files = [];

    /** @var list<string> */
    private array $directories = [];

    protected function tearDown(): void
    {
        foreach ($this->files as $file) {
            if (is_file($file)) {
                unlink($file);
            }
        }
        foreach ($this->directories as $directory) {
            if (is_dir($directory)) {
                rmdir($directory);
            }
        }
        $this->files = $this->directories = [];
        parent::tearDown();
    }

    /** An object whose text is `$text`, as a Twig value may be. */
    protected static function text(string $text): \Stringable
    {
        return new class($text) implements \Stringable {
            public function __construct(private readonly string $text)
            {
            }

            public function __toString(): string
            {
                return $this->text;
            }
        };
    }

    protected function assertTemplateHolds(string $html, string $class): void
    {
        $root = $this->templateContent($html);
        self::assertCount(1, $root->filter('body > *'), 'the template holds one root element: '.$root->html());
        self::assertCount(1, $root->filter('body > .'.$class), $root->html());
    }

    /** The one template target, inside the controller's element and nowhere else: its content, under a body. */
    protected function templateContent(string $html): Crawler
    {
        $crawler = new Crawler($html);
        $templates = $crawler->filter(self::CONTROLLER.' '.self::TEMPLATE);
        self::assertCount(1, $templates, 'one template target, inside the controller\'s element');
        self::assertCount(1, $crawler->filter(self::TEMPLATE), 'and none elsewhere');
        // the template's content is a fragment: read it as markup
        $content = trim((string) preg_replace('/^<template[^>]*>|<\/template>$/', '', trim($templates->outerHtml())));

        return new Crawler('<body>'.$content.'</body>');
    }

    /** Two roots, rendered as given: both, in order, neither wrapped nor dropped (UX Dropzone refuses them at connect). */
    protected function assertTemplateHoldsBothRoots(string $html): void
    {
        $root = $this->templateContent($html);
        self::assertCount(2, $root->filter('body > *'), 'both roots, unwrapped: '.$root->html());
        self::assertSame(['first-item', 'second-item'], $root->filter('body > li')->each(static fn (Crawler $item): string => (string) $item->attr('class')));
    }

    protected function zone(string $html): Crawler
    {
        $zone = (new Crawler($html))->filter(self::CONTROLLER);
        self::assertCount(1, $zone, 'one element runs the UX Dropzone controller');

        return $zone;
    }

    /** @param array<string, mixed> $options */
    protected function renderForm(array $options, string $theme = ''): string
    {
        $form = self::hostFormFactory()->createNamed('upload', DropzoneType::class, null, $options);
        $twig = self::hostTwig();
        $source = '{{ form_widget(form) }}';
        if ('' !== $theme) {
            // an app's own form theme: a template of its own, on a namespace of the test's
            $directory = sys_get_temp_dir().'/dropzone-theme-'.bin2hex(random_bytes(6));
            mkdir($directory);
            file_put_contents($directory.'/theme.html.twig', $theme);
            $this->files[] = $directory.'/theme.html.twig';
            $this->directories[] = $directory;
            $loader = $twig->getLoader();
            $filesystem = $loader instanceof ChainLoader
                ? array_values(array_filter($loader->getLoaders(), static fn ($inner) => $inner instanceof FilesystemLoader))[0]
                : $loader;
            self::assertInstanceOf(FilesystemLoader::class, $filesystem);
            $filesystem->addPath($directory, 'DropzoneTest');
            $source = "{% form_theme form '@DropzoneTest/theme.html.twig' %}".$source;
        }

        return $twig->createTemplate($source)->render(['form' => $form->createView()]);
    }

    /**
     * @param array<string, mixed> $options
     *
     * @return FormInterface<mixed>
     */
    protected function submit(array $options, int $count): FormInterface
    {
        $form = self::hostFormFactory()->createNamed('upload', DropzoneType::class, null, ['csrf_protection' => false] + $options);
        $files = [];
        for ($i = 0; $i < $count; ++$i) {
            $path = (string) tempnam(sys_get_temp_dir(), 'dropzone-');
            file_put_contents($path, "file {$i}\n");
            $this->files[] = $path;
            $files[] = new UploadedFile($path, "file-{$i}.txt", 'text/plain', null, true);
        }
        $form->submit($files);

        return $form;
    }
}
