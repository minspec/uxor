<?php

namespace App\Tests\OAuth;

use App\Tests\OAuth\Support\OAuthProviderFixture;
use App\Tests\Support\FixtureValues;
use App\UXor\OAuth\LeagueProvider;
use App\UXor\OAuth\ProviderRegistry;
use App\UXor\OAuth\RemoteIdentity;
use GuzzleHttp\Handler\MockHandler;
use GuzzleHttp\Psr7\Response;
use League\OAuth2\Client\Provider\Facebook;
use League\OAuth2\Client\Provider\Github;
use League\OAuth2\Client\Provider\Google;
use PHPUnit\Framework\TestCase;
use Psr\Http\Message\RequestInterface;

/** Real provider token exchanges, PKCE parameters, ProviderRegistry guards, and RemoteIdentity invariants. */
final class ProviderExchangeTest extends TestCase
{
    public function testGoogleExchangeVerifiesTheIdTokenAndKeepsTheStableSubject(): void
    {
        $claims = OAuthProviderFixture::claims();
        $handler = new MockHandler([
            static function (RequestInterface $request) use ($claims): Response {
                parse_str((string) $request->getBody(), $body);
                self::assertSame(OAuthProviderFixture::VERIFIER, $body['code_verifier']);
                self::assertSame(OAuthProviderFixture::CALLBACK, $body['redirect_uri']);

                return OAuthProviderFixture::json([
                    'access_token' => FixtureValues::value('fixture', 'access', 'token'),
                    'token_type' => 'Bearer',
                    'id_token' => OAuthProviderFixture::token($claims),
                ]);
            },
        ]);
        $client = new Google(
            ['clientId' => OAuthProviderFixture::CLIENT_ID, 'clientSecret' => FixtureValues::value('fixture', 'secret')],
            ['httpClient' => OAuthProviderFixture::client($handler)],
        );
        $provider = new LeagueProvider('google', $client, OAuthProviderFixture::googleVerifier());
        $identity = $provider->exchange('fixture-code', OAuthProviderFixture::VERIFIER, OAuthProviderFixture::NONCE, OAuthProviderFixture::CALLBACK);

        self::assertSame('stable-google-subject', $identity->subject);
        self::assertSame('member@example.com', $identity->email);
        self::assertTrue($identity->emailVerified);
    }

    public function testPkceMatchesThePublishedS256ExampleForGoogleAndGithub(): void
    {
        $providers = [
            new LeagueProvider(
                'google',
                new Google(['clientId' => OAuthProviderFixture::CLIENT_ID, 'clientSecret' => FixtureValues::value('fixture', 'secret')]),
                OAuthProviderFixture::googleVerifier(),
            ),
            new LeagueProvider(
                'github',
                new Github(['clientId' => 'fixture-client', 'clientSecret' => FixtureValues::value('fixture', 'secret')]),
            ),
        ];
        foreach ($providers as $provider) {
            $url = $provider->authorizationUrl('fixture-state', OAuthProviderFixture::VERIFIER, OAuthProviderFixture::NONCE, OAuthProviderFixture::CALLBACK);
            parse_str((string) parse_url($url, PHP_URL_QUERY), $query);

            self::assertSame('E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM', $query['code_challenge']);
            self::assertSame('S256', $query['code_challenge_method']);
            self::assertSame('fixture-state', $query['state']);
            self::assertSame(OAuthProviderFixture::CALLBACK, $query['redirect_uri']);
        }
    }

    public function testGithubSelectsTheVerifiedPrimaryEmailInsteadOfTheFirstAddress(): void
    {
        $handler = new MockHandler([
            OAuthProviderFixture::json(['access_token' => FixtureValues::value('fixture', 'access', 'token'), 'token_type' => 'Bearer']),
            OAuthProviderFixture::json(['id' => 42, 'login' => 'member', 'email' => 'public-but-unverified@example.com']),
            OAuthProviderFixture::json([
                ['email' => 'unverified@example.com', 'verified' => false, 'primary' => false],
                ['email' => 'member@example.com', 'verified' => true, 'primary' => true],
            ]),
        ]);
        $provider = new LeagueProvider(
            'github',
            new Github(['clientId' => 'fixture-client', 'clientSecret' => FixtureValues::value('fixture', 'secret')], ['httpClient' => OAuthProviderFixture::client($handler)]),
        );
        $identity = $provider->exchange('fixture-code', OAuthProviderFixture::VERIFIER, OAuthProviderFixture::NONCE, OAuthProviderFixture::CALLBACK);

        self::assertSame('42', $identity->subject);
        self::assertSame('member@example.com', $identity->email);
        self::assertTrue($identity->emailVerified);
    }

    public function testGithubMissingEmailDoesNotInventARegistrationAddress(): void
    {
        $handler = new MockHandler([
            OAuthProviderFixture::json(['access_token' => FixtureValues::value('fixture', 'access', 'token'), 'token_type' => 'Bearer']),
            OAuthProviderFixture::json(['id' => 42, 'login' => 'member', 'email' => 'public@example.com']),
            OAuthProviderFixture::json([['email' => 'unverified@example.com', 'verified' => false, 'primary' => true]]),
        ]);
        $provider = new LeagueProvider(
            'github',
            new Github(['clientId' => 'fixture-client', 'clientSecret' => FixtureValues::value('fixture', 'secret')], ['httpClient' => OAuthProviderFixture::client($handler)]),
        );
        $identity = $provider->exchange('fixture-code', OAuthProviderFixture::VERIFIER, OAuthProviderFixture::NONCE, OAuthProviderFixture::CALLBACK);

        self::assertNull($identity->email);
        self::assertFalse($identity->emailVerified);
    }

    public function testFacebookUsesConfidentialExchangeAndAppSecretProofWithoutClaimingPkce(): void
    {
        $fixtureSecret = FixtureValues::value('fixture', 'secret');
        $fixtureAccessToken = FixtureValues::value('fixture', 'access', 'token');
        $handler = new MockHandler([
            static function (RequestInterface $request) use ($fixtureSecret, $fixtureAccessToken): Response {
                parse_str((string) $request->getBody(), $body);
                self::assertSame($fixtureSecret, $body['client_secret']);
                self::assertArrayNotHasKey('code_verifier', $body);

                return OAuthProviderFixture::json(['access_token' => $fixtureAccessToken, 'token_type' => 'Bearer']);
            },
            static function (RequestInterface $request) use ($fixtureSecret, $fixtureAccessToken): Response {
                parse_str($request->getUri()->getQuery(), $query);
                self::assertSame(hash_hmac('sha256', $fixtureAccessToken, $fixtureSecret), $query['appsecret_proof']);

                return OAuthProviderFixture::json(['id' => 'facebook-subject', 'name' => 'Member', 'email' => 'member@example.com']);
            },
        ]);
        $client = new Facebook([
            'clientId' => 'fixture-client', 'clientSecret' => $fixtureSecret, 'graphApiVersion' => 'v23.0',
            'fields' => ['id', 'name', 'email', 'picture'],
        ], ['httpClient' => OAuthProviderFixture::client($handler)]);
        $provider = new LeagueProvider('facebook', $client);
        parse_str((string) parse_url($provider->authorizationUrl('fixture-state', OAuthProviderFixture::VERIFIER, OAuthProviderFixture::NONCE, OAuthProviderFixture::CALLBACK), PHP_URL_QUERY), $query);
        self::assertArrayNotHasKey('code_challenge', $query);
        $identity = $provider->exchange('fixture-code', OAuthProviderFixture::VERIFIER, OAuthProviderFixture::NONCE, OAuthProviderFixture::CALLBACK);

        self::assertSame('facebook-subject', $identity->subject);
        self::assertFalse($identity->emailVerified);
    }

    public function testRegistryRejectsDuplicateProviderKeys(): void
    {
        $provider = new LeagueProvider('github', new Github(['clientId' => 'fixture-client', 'clientSecret' => FixtureValues::value('fixture', 'secret')]));
        $this->expectException(\InvalidArgumentException::class);

        new ProviderRegistry([$provider, $provider]);
    }

    public function testRegistryRejectsAnUnconfiguredProvider(): void
    {
        $registry = new ProviderRegistry([]);
        $this->expectException(\InvalidArgumentException::class);

        $registry->get('unknown');
    }

    public function testRemoteIdentityRejectsAVerifiedEmailWithoutAnAddress(): void
    {
        $this->expectException(\InvalidArgumentException::class);

        new RemoteIdentity('github', '42', null, true, 'Member');
    }
}
