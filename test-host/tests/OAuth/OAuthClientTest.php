<?php

namespace App\Tests\OAuth;

use App\Tests\OAuth\Support\OAuthClientTestCase;
use App\UXor\OAuth\ProviderInterface;
use App\UXor\OAuth\RemoteIdentity;
use PHPUnit\Framework\Attributes\DataProvider;
use Symfony\Component\Security\Core\Exception\CustomUserMessageAuthenticationException;

final class OAuthClientTest extends OAuthClientTestCase
{
    public function testTheCallbackUsesTheExactVerifierNonceAndRedirectUriFromAuthorization(): void
    {
        $authorization = [];
        $identity = new RemoteIdentity('github', 'provider-user-1', null, false, 'Fixture user');
        $provider = $this->createMock(ProviderInterface::class);
        $provider->method('key')->willReturn('github');
        $provider->expects(self::once())->method('authorizationUrl')->willReturnCallback(
            static function (string $state, string $verifier, string $nonce, string $redirectUri) use (&$authorization): string {
                $authorization = [$state, $verifier, $nonce, $redirectUri];

                return 'https://provider.test/authorize?state='.$state;
            },
        );
        $provider->expects(self::once())->method('exchange')->willReturnCallback(
            static function (string $code, string $verifier, string $nonce, string $redirectUri) use (&$authorization, $identity): RemoteIdentity {
                self::assertSame('code-from-provider', $code);
                self::assertSame([$authorization[1], $authorization[2], $authorization[3]], [$verifier, $nonce, $redirectUri]);

                return $identity;
            },
        );
        $client = $this->client($provider);

        $url = $client->start('github', '/projects?view=recent');
        self::assertSame('https://provider.test/authorize?state='.$authorization[0], $url);
        self::assertSame('https://uxor.test/app/oauth/github/check', $authorization[3]);
        $result = $client->complete($this->callbackRequest('github', ['state' => $authorization[0], 'code' => 'code-from-provider']));

        self::assertSame($identity, $result->identity);
        self::assertSame('/projects?view=recent', $result->attempt->target);
        self::assertSame($authorization[0], $result->attempt->state);
        $this->assertRejected($client, $this->callbackRequest('github', ['state' => $authorization[0], 'code' => 'code-from-provider']));
    }

    public function testCancellationConsumesTheAttemptAndNeverExchangesACode(): void
    {
        $provider = $this->providerWithoutExchange('github');
        $client = $this->client($provider);
        $attempt = $this->attempts->begin('github', '/projects');

        $this->assertRejected($client, $this->callbackRequest('github', ['state' => $attempt->state, 'error' => 'access_denied', 'code' => 'ignored-code']));
        $this->assertRejected($client, $this->callbackRequest('github', ['state' => $attempt->state, 'code' => 'replayed-code']));
    }

    /** @return iterable<string, array{string}> */
    public static function validOpaqueCodes(): iterable
    {
        yield 'URL punctuation' => ['code+/%2f=.~'];
        yield 'spaces are opaque' => [' code '];
        yield 'maximum length' => [str_repeat('a', 4096)];
    }

    #[DataProvider('validOpaqueCodes')]
    public function testAValidOpaqueCodeReachesTheProviderUnchanged(string $code): void
    {
        $provider = $this->createMock(ProviderInterface::class);
        $provider->method('key')->willReturn('github');
        $identity = new RemoteIdentity('github', 'provider-user-1', null, false, 'Fixture user');
        $attempt = $this->attempts->begin('github', '/projects');
        $provider->expects(self::once())->method('exchange')
            ->with($code, $attempt->verifier, $attempt->nonce, 'https://uxor.test/app/oauth/github/check')
            ->willReturn($identity);

        $result = $this->client($provider)->complete($this->callbackRequest('github', ['state' => $attempt->state, 'code' => $code]));

        self::assertSame($identity, $result->identity);
    }

    public function testAProviderExchangeFailureCannotBeRetriedWithTheSameState(): void
    {
        $provider = $this->createMock(ProviderInterface::class);
        $provider->method('key')->willReturn('github');
        $provider->expects(self::once())->method('exchange')->willThrowException(new CustomUserMessageAuthenticationException('The provider is unavailable.'));
        $client = $this->client($provider);
        $attempt = $this->attempts->begin('github', '/projects');
        $callback = $this->callbackRequest('github', ['state' => $attempt->state, 'code' => 'valid-code']);

        $this->assertRejected($client, $callback);
        $this->assertRejected($client, $callback);
    }

    public function testACallbackForAnotherProviderCannotExchangeOrReuseTheAttempt(): void
    {
        $client = $this->client($this->providerWithoutExchange('github'), $this->providerWithoutExchange('google'));
        $attempt = $this->attempts->begin('github', '/projects');

        $this->assertRejected($client, $this->callbackRequest('google', ['state' => $attempt->state, 'code' => 'valid-code']));
        $this->assertRejected($client, $this->callbackRequest('github', ['state' => $attempt->state, 'code' => 'valid-code']));
    }
}
