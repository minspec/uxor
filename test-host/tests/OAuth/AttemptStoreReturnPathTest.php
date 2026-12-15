<?php

namespace App\Tests\OAuth;

use App\Tests\OAuth\Support\AttemptStoreTestCase;
use PHPUnit\Framework\Attributes\DataProvider;

final class AttemptStoreReturnPathTest extends AttemptStoreTestCase
{
    public function testLinkingCannotStartWithoutAnAuthenticatedAccount(): void
    {
        $this->expectException(\InvalidArgumentException::class);
        $this->attempts->begin('github', '/settings/accounts', 'link');
    }

    /** @return iterable<string, array{string}> */
    public static function unsafeTargets(): iterable
    {
        yield 'external URL' => ['https://example.com/'];
        yield 'protocol relative URL' => ['//example.com/'];
        yield 'relative path' => ['projects'];
        yield 'empty path' => [''];
        yield 'backslash authority' => ['/\\example.com/'];
        yield 'backslash in path' => ['/projects\\other'];
        yield 'line feed' => ["/projects\nLocation:evil"];
        yield 'carriage return' => ["/projects\r"];
        yield 'NUL' => ["/projects\0"];
        yield 'tab' => ["/projects\t"];
        yield 'space' => ['/projects other'];
        yield 'DEL' => ["/projects\x7f"];
    }

    #[DataProvider('unsafeTargets')]
    public function testAnUnsafeReturnPathCannotBeSaved(string $target): void
    {
        $this->expectException(\InvalidArgumentException::class);
        $this->attempts->begin('github', $target);
    }

    /** @return iterable<string, array{string}> */
    public static function localTargets(): iterable
    {
        yield 'root' => ['/'];
        yield 'path and query' => ['/projects?sort=name&page=2'];
        yield 'escaped query value' => ['/search?q=two%20words'];
        yield 'fragment' => ['/settings#accounts'];
        yield 'Unicode path' => ['/projects/café'];
    }

    #[DataProvider('localTargets')]
    public function testALocalReturnPathIsPreserved(string $target): void
    {
        $attempt = $this->attempts->begin('github', $target);

        self::assertSame($target, $this->attempts->consume($attempt->state, 'github')->target);
    }
}
