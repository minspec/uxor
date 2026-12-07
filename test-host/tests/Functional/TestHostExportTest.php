<?php

namespace App\Tests\Functional;

use Symfony\Bundle\FrameworkBundle\Test\WebTestCase;

/** Runtime examples supplied to the published website. */
final class TestHostExportTest extends WebTestCase
{
    private static function page(string $path): string
    {
        $client = static::createClient();
        $client->request('GET', $path);
        self::assertResponseIsSuccessful();

        return (string) $client->getResponse()->getContent();
    }

    public function testThePreviewIsNotIndexed(): void
    {
        $preview = self::page('/preview/button/default?theme=light');
        self::assertStringContainsString('<meta name="robots" content="noindex">', $preview);
        self::assertStringNotContainsString('rel="canonical"', $preview);
    }
}
