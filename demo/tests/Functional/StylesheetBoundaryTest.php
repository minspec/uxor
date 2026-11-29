<?php

namespace App\Tests\Functional;

use PHPUnit\Framework\Attributes\DataProvider;
use Symfony\Bundle\FrameworkBundle\Test\WebTestCase;

final class StylesheetBoundaryTest extends WebTestCase
{
    /** @return iterable<string, array{string, string, int}> */
    public static function pages(): iterable
    {
        yield 'demo dashboard' => ['/demo', 'demo-app', 200];
        yield 'demo settings layout' => ['/demo/settings/profile', 'demo-app', 200];
        yield 'demo sign-in layout' => ['/demo/login', 'demo-app', 200];
        yield 'demo blank layout' => ['/demo/blank', 'demo-app', 200];
        yield 'demo error layout' => ['/demo/not-found', 'demo-app', 404];
        yield 'forms fixture' => ['/forms', 'toolkit-fixtures', 200];
        yield 'lab with an additional stylesheet' => ['/lab/dropdown-turbo/two', 'toolkit-fixtures', 200];
        yield 'recipe preview' => ['/preview/button/default?theme=light', 'toolkit-fixtures', 200];
        yield 'OAuth sign-in fixture' => ['/oauth-demo/login', 'toolkit-fixtures', 200];
        // the layout fixture: each template sets its stylesheet itself, over the kit layout's empty block
        yield 'layout fixture app layout' => ['/lab/layouts/app', 'toolkit-fixtures', 200];
        yield 'layout fixture settings profile' => ['/lab/layouts/settings/profile', 'toolkit-fixtures', 200];
        yield 'layout fixture settings section' => ['/lab/layouts/settings/two', 'toolkit-fixtures', 200];
        yield 'layout fixture sign-in' => ['/lab/layouts/auth/login', 'toolkit-fixtures', 200];
        yield 'layout fixture sign-up' => ['/lab/layouts/auth/signup', 'toolkit-fixtures', 200];
        yield 'layout fixture forgot password' => ['/lab/layouts/auth/forgot-password', 'toolkit-fixtures', 200];
        yield 'layout fixture blank layout' => ['/lab/layouts/blank', 'toolkit-fixtures', 200];
        yield 'layout fixture error layout' => ['/lab/layouts/error', 'toolkit-fixtures', 404];
    }

    #[DataProvider('pages')]
    public function testEachPageLoadsItsOwnStylesheet(string $url, string $expected, int $status): void
    {
        $client = self::createClient();
        $page = $client->request('GET', $url);

        self::assertResponseStatusCodeSame($status);
        $links = $page->filter('head link[rel="stylesheet"][href^="/assets/styles/app-"], head link[rel="stylesheet"][href^="/assets/styles/demo-app-"], head link[rel="stylesheet"][href^="/assets/styles/toolkit-fixtures-"]');
        self::assertCount(1, $links);
        self::assertStringStartsWith('/assets/styles/'.$expected.'-', (string) $links->attr('href'));
        self::assertSame('dynamic', $links->attr('data-turbo-track'));
    }
}
