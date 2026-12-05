<?php

namespace UXor\Website\Tests;

use PHPUnit\Framework\TestCase;
use Symfony\Component\Filesystem\Filesystem;
use UXor\Website\WebsiteAssets;

require_once dirname(__DIR__).'/vendor/autoload.php';

final class WebsiteAssetsTest extends TestCase
{
    public function testMinifyCssStripsCommentsAndWhitespaceWhilePreservingCalcAndStrings(): void
    {
        $input = <<<'CSS'
            /* Header comment */
            :root {
                --gap: calc(100vh - 2rem);
                background: url("./hero.webp") center / cover;
            }
            .card > a:hover, .card:has(.recipe-link:hover) {
                content: "a : b ; c";
                color: var(--link);
            }
            CSS;

        $minified = WebsiteAssets::minifyCss($input);
        self::assertStringNotContainsString('Header comment', $minified);
        self::assertStringContainsString('calc(100vh - 2rem)', $minified);
        self::assertStringContainsString('content:"a : b ; c"', $minified);
        self::assertStringContainsString('.card>a:hover,.card:has(.recipe-link:hover){', $minified);
        self::assertStringNotContainsString(';}', $minified);
    }

    public function testMinifyJsRemovesCommentsAndBlankLinesWhilePreservingUrlsInStrings(): void
    {
        $input = <<<'JS'
            // Leading comment
            const url = 'https://example.com/path'; /* inline */
            /* multi
               line */
            const ok = true;
            JS;

        $minified = WebsiteAssets::minifyJs($input);
        self::assertSame("const url = 'https://example.com/path';\nconst ok = true;\n", $minified);
    }

    public function testPublishHashesPageAssetsRewritesCssUrlsAndKeepsOgImageStable(): void
    {
        $fs = new Filesystem();
        $tmp = sys_get_temp_dir().'/uxor-assets-'.bin2hex(random_bytes(6));
        try {
            $map = WebsiteAssets::publish(dirname(__DIR__).'/assets', $tmp);
            self::assertSame('og-image.jpg', $map['og-image.jpg']);
            self::assertMatchesRegularExpression('/^hero\.[0-9a-f]{8}\.webp$/', $map['hero.webp']);
            self::assertMatchesRegularExpression('/^site\.[0-9a-f]{8}\.css$/', $map['site.css']);
            self::assertMatchesRegularExpression('/^site\.[0-9a-f]{8}\.js$/', $map['site.js']);
            self::assertFileExists($tmp.'/'.$map['site.css']);
            self::assertFileExists($tmp.'/'.$map['hero.webp']);
            self::assertFileExists($tmp.'/og-image.jpg');

            $builtCss = $fs->readFile($tmp.'/'.$map['site.css']);
            self::assertStringContainsString('url("./'.$map['hero.webp'].'")', $builtCss);
            self::assertStringNotContainsString('url("./hero.webp")', $builtCss);
            self::assertLessThan(filesize(dirname(__DIR__).'/assets/site.css'), strlen($builtCss));
            self::assertLessThan(filesize(dirname(__DIR__).'/assets/site.js'), filesize($tmp.'/'.$map['site.js']));
        } finally {
            $fs->remove($tmp);
        }
    }

    public function testPublishRejectsRelativeAndAbsoluteSymlinksWithoutPublishingCanary(): void
    {
        $fs = new Filesystem();
        $root = sys_get_temp_dir().'/uxor-assets-symlink-'.bin2hex(random_bytes(6));
        try {
            $canary = $root.'/outside-canary.txt';
            $fs->dumpFile($canary, 'TOP-SECRET-CANARY-VALUE');

            foreach (['relative' => '../outside-canary.txt', 'absolute' => $canary] as $kind => $linkTarget) {
                $src = $root.'/src-'.$kind;
                $out = $root.'/out-'.$kind;
                $fs->mkdir($src);
                $fs->dumpFile($src.'/site.js', "console.log('ok');\n");
                symlink($linkTarget, $src.'/og-image.jpg');

                $failed = false;
                try {
                    WebsiteAssets::publish($src, $out);
                } catch (\RuntimeException $exception) {
                    $failed = true;
                    self::assertStringContainsString('symlink', strtolower($exception->getMessage()));
                }

                self::assertTrue($failed, "Expected {$kind} symlink in website assets to be rejected");
                self::assertDirectoryDoesNotExist($out, "Expected {$kind} rejection to leave target directory unpublished");
            }
        } finally {
            $fs->remove($root);
        }
    }
}
