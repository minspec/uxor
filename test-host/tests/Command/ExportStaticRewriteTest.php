<?php

declare(strict_types=1);

namespace App\Tests\Command;

use App\Command\ExportStaticCommand;
use Dom\HTMLDocument;
use PHPUnit\Framework\TestCase;

final class ExportStaticRewriteTest extends TestCase
{
    private const PATH = '/preview/data-table/default?theme=dark';

    public function testOnlyTheLiveControllerTokenIsRemoved(): void
    {
        $page = self::rewrite(<<<'HTML'
            <div id="one" data-controller='live other&#9;live live-search'></div>
            <div id="two" DATA-CONTROLLER="table live"></div>
            <div id="three" data-controller="live" data-live-name-value="Cart"></div>
            HTML);

        self::assertSame('other live-search', $page->getElementById('one')?->getAttribute('data-controller'));
        self::assertSame('table', $page->getElementById('two')?->getAttribute('data-controller'));
        $cart = $page->getElementById('three');
        self::assertNotNull($cart);
        self::assertSame('', $cart->getAttribute('data-controller'));
        self::assertSame('Cart', $cart->getAttribute('data-live-name-value'));
    }

    public function testExampleTextCommentsAndOrdinaryScriptsStayIntact(): void
    {
        $example = 'data-controller="live demo" "/assets/app.js" /preview/a/b?theme=dark';
        $page = self::rewrite(<<<HTML
            <script>const example = '$example';</script>
            <!--$example--><code title='$example'>$example</code>
            HTML);
        $code = $page->querySelector('code');

        self::assertSame("const example = '$example';", $page->querySelector('script')?->textContent);
        self::assertNotNull($code);
        self::assertSame($example, $code->previousSibling?->nodeValue);
        self::assertSame($example, $code->textContent);
        self::assertSame($example, $code->getAttribute('title'));
    }

    public function testPreviewLinksPreserveTheQueryAndFragmentAndOnlyTheCurrentFormGetsATheme(): void
    {
        $page = self::rewrite(<<<'HTML'
            <a href="/uxor/preview/button/default?theme=light&amp;sort=name&amp;dir=asc#rows">Étape</a>
            <a id="other" href="https://example.com/preview/button/default?theme=light">External</a>
            <form action='/uxor/preview/data-table/default'></form>
            <form id="search" action="/uxor/search"></form>
            HTML);

        $link = $page->querySelector('a');
        self::assertNotNull($link);
        self::assertSame('/uxor/preview/button/default/light/?sort=name&dir=asc#rows', $link->getAttribute('href'));
        self::assertSame('Étape', $link->textContent);
        self::assertSame('https://example.com/preview/button/default?theme=light', $page->getElementById('other')?->getAttribute('href'));
        self::assertSame('/uxor/preview/data-table/default/dark/', $page->querySelector('form')?->getAttribute('action'));
        self::assertSame('/uxor/search', $page->getElementById('search')?->getAttribute('action'));
    }

    public function testAssetUrlsInAttributesAndImportMapKeysAndValuesGetTheBasePathOnce(): void
    {
        $page = self::rewrite(<<<'HTML'
            <link rel="modulepreload" href='/assets/app.js'>
            <script type="importmap" nonce="abc">
            {
                "imports": {"app":"\/assets\/app.js","\/assets\/util.js":"/assets/util-123.js","css":"data:text/javascript,"},
                "scopes": {"/assets/lib/":{"util":"/assets/util-123.js"}},
                "integrity": {"/assets/app.js":"sha384-example"},
                "other": {"text":"/assets/literal", "example":"\u003C/script\u003E"}
            }
            </script>
            <script src="/assets/app.js"></script>
            <img src="/uxor/assets/logo.png" alt="Logo">
            HTML);

        self::assertSame('/uxor/assets/app.js', $page->querySelector('link')?->getAttribute('href'));
        self::assertSame('/uxor/assets/app.js', $page->querySelector('script[src]')?->getAttribute('src'));
        self::assertSame('/uxor/assets/logo.png', $page->querySelector('img')?->getAttribute('src'));
        $script = $page->querySelector('script[type="importmap"]');
        self::assertNotNull($script);
        self::assertSame('abc', $script->getAttribute('nonce'));
        self::assertSame([
            'imports' => ['app' => '/uxor/assets/app.js', '/uxor/assets/util.js' => '/uxor/assets/util-123.js', 'css' => 'data:text/javascript,'],
            'scopes' => ['/uxor/assets/lib/' => ['util' => '/uxor/assets/util-123.js']],
            'integrity' => ['/uxor/assets/app.js' => 'sha384-example'],
            'other' => ['text' => '/assets/literal', 'example' => '</script>'],
        ], json_decode($script->textContent ?? '', associative: true, flags: \JSON_THROW_ON_ERROR));
    }

    public function testRootExportKeepsAssetUrlsAndMovesTheThemeIntoThePath(): void
    {
        $page = self::rewrite('<a href="/preview/button/default?theme=dark"></a><img src="/assets/icon.svg">', '');

        self::assertSame('/preview/button/default/dark/', $page->querySelector('a')?->getAttribute('href'));
        self::assertSame('/assets/icon.svg', $page->querySelector('img')?->getAttribute('src'));
    }

    public function testAPrefixUnderAssetsIsAppliedOnlyOnce(): void
    {
        $page = self::rewrite(<<<'HTML'
            <a href="/assets/kit/preview/button/default?tag=a%2Bb&amp;theme=light&amp;tag=b#rows">Open</a>
            <img src="/assets/kit/assets/icon.svg">
            <script type="importmap">{"imports":{"app":"/assets/kit/assets/app.js"}}</script>
            HTML, '/assets/kit');

        self::assertSame('/assets/kit/preview/button/default/light/?tag=a%2Bb&tag=b#rows', $page->querySelector('a')?->getAttribute('href'));
        self::assertSame('/assets/kit/assets/icon.svg', $page->querySelector('img')?->getAttribute('src'));
        self::assertJsonStringEqualsJsonString(
            '{"imports":{"app":"/assets/kit/assets/app.js"}}',
            $page->querySelector('script')->textContent ?? '',
        );
    }

    public function testInvalidImportMapFailsTheExportWithThePreviewPath(): void
    {
        $this->expectException(\RuntimeException::class);
        $this->expectExceptionMessageIsOrContains('import map on '.self::PATH);

        self::rewrite('<script type="importmap">{"imports":</script>');
    }

    private static function rewrite(string $body, string $basePath = '/uxor'): HTMLDocument
    {
        $html = '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>'.$body.'</body></html>';

        return HTMLDocument::createFromString(ExportStaticCommand::rewrite($html, $basePath, self::PATH));
    }
}
