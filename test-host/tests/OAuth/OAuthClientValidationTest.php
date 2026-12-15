<?php

namespace App\Tests\OAuth;

use App\Tests\OAuth\Support\OAuthClientTestCase;
use App\UXor\OAuth\ProviderInterface;
use App\UXor\OAuth\RemoteIdentity;
use PHPUnit\Framework\Attributes\DataProvider;

final class OAuthClientValidationTest extends OAuthClientTestCase
{
    /** @return iterable<string, array{mixed}> */
    public static function malformedStates(): iterable
    {
        yield 'missing state' => [null];
        yield 'array state' => [['state']];
        yield 'empty state' => [''];
        yield 'short state' => ['abcd'];
        yield 'non-hex state' => [str_repeat('z', 64)];
        yield 'uppercase state' => [str_repeat('A', 64)];
        yield 'state with newline' => [str_repeat('a', 64)."\n"];
    }

    #[DataProvider('malformedStates')]
    public function testMalformedStateNeverReachesTheProvider(mixed $state): void
    {
        $client = $this->client($this->providerWithoutExchange('github'));

        $this->assertRejected($client, $this->callbackRequest('github', ['state' => $state, 'code' => 'some-code']));
    }

    /** @return iterable<string, array{mixed}> */
    public static function malformedCodes(): iterable
    {
        yield 'missing code' => [null];
        yield 'array code' => [['code']];
        yield 'empty code' => [''];
        yield 'oversized code' => [str_repeat('a', 4097)];
        yield 'NUL in code' => ["code\0suffix"];
        yield 'newline in code' => ["code\n"];
        yield 'DEL in code' => ["code\x7f"];
        yield 'non-ASCII code' => ['codé'];
    }

    #[DataProvider('malformedCodes')]
    public function testAMalformedCodeConsumesTheAttemptBeforeAnyExchange(mixed $code): void
    {
        $client = $this->client($this->providerWithoutExchange('github'));
        $attempt = $this->attempts->begin('github', '/projects');

        $this->assertRejected($client, $this->callbackRequest('github', ['state' => $attempt->state, 'code' => $code]));
        $this->assertRejected($client, $this->callbackRequest('github', ['state' => $attempt->state, 'code' => 'later-valid-code']));
    }

    public function testAnIdentityForAnotherProviderIsRejectedAndTheAttemptCannotBeReplayed(): void
    {
        $provider = $this->createMock(ProviderInterface::class);
        $provider->method('key')->willReturn('github');
        $provider->expects(self::once())->method('exchange')->willReturn(new RemoteIdentity('google', 'other-user', null, false, 'Other user'));
        $client = $this->client($provider);
        $attempt = $this->attempts->begin('github', '/projects');
        $callback = $this->callbackRequest('github', ['state' => $attempt->state, 'code' => 'valid-code']);

        $this->assertRejected($client, $callback);
        $this->assertRejected($client, $callback);
    }
}
