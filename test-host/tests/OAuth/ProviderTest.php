<?php

namespace App\Tests\OAuth;

use App\Tests\OAuth\Support\OAuthProviderFixture;
use App\Tests\Support\FixtureValues;
use App\UXor\OAuth\GoogleIdTokenVerifier;
use App\UXor\OAuth\LeagueProvider;
use Firebase\JWT\JWT;
use GuzzleHttp\Handler\MockHandler;
use GuzzleHttp\Psr7\HttpFactory;
use GuzzleHttp\Psr7\Response;
use League\OAuth2\Client\Provider\Google;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\TestCase;
use Psr\Http\Message\RequestInterface;
use Symfony\Component\Cache\Adapter\ArrayAdapter;

/** Real JWT signature and JWKS verification against GoogleIdTokenVerifier, with only HTTP transport replaced. */
final class ProviderTest extends TestCase
{
    public function testGoogleAcceptsARealSignedTokenWithMatchingClaims(): void
    {
        $claims = OAuthProviderFixture::claims();
        $verifier = OAuthProviderFixture::googleVerifier();

        self::assertSame($claims, $verifier->verify(OAuthProviderFixture::token($claims), OAuthProviderFixture::NONCE));
    }

    /** @return iterable<string, array{array<string, mixed>}> */
    public static function invalidClaims(): iterable
    {
        yield 'wrong issuer' => [['iss' => 'https://attacker.example']];
        yield 'wrong audience' => [['aud' => 'another-client']];
        yield 'wrong presenter' => [['azp' => 'another-client']];
        yield 'multiple audiences without presenter' => [['aud' => [OAuthProviderFixture::CLIENT_ID, 'another-client']]];
        yield 'expired' => [['exp' => time() - 60]];
        yield 'missing expiry' => [['exp' => null]];
        yield 'expiry has the wrong type' => [['exp' => (string) (time() + 3600)]];
        yield 'issued in the future' => [['iat' => time() + 3600]];
        yield 'missing issued time' => [['iat' => null]];
        yield 'wrong nonce' => [['nonce' => 'other-transaction']];
        yield 'missing nonce' => [['nonce' => null]];
        yield 'missing subject' => [['sub' => null]];
        yield 'empty subject' => [['sub' => '']];
    }

    /** @param array<string, mixed> $overrides */
    #[DataProvider('invalidClaims')]
    public function testGoogleRejectsIncorrectClaims(array $overrides): void
    {
        $this->expectException(\UnexpectedValueException::class);

        OAuthProviderFixture::googleVerifier()->verify(
            OAuthProviderFixture::token(array_replace(OAuthProviderFixture::claims(), $overrides)),
            OAuthProviderFixture::NONCE,
        );
    }

    public function testGoogleRejectsATamperedSignature(): void
    {
        $token = OAuthProviderFixture::token(OAuthProviderFixture::claims());
        [$header, $payload, $signature] = explode('.', $token);
        $signature[0] = 'A' === $signature[0] ? 'B' : 'A';
        $this->expectException(\UnexpectedValueException::class);

        OAuthProviderFixture::googleVerifier()->verify($header.'.'.$payload.'.'.$signature, OAuthProviderFixture::NONCE);
    }

    public function testGoogleUsesThePinnedKeyEndpointAndCachedKeys(): void
    {
        $requests = [];
        $handler = new MockHandler([
            static function (RequestInterface $request) use (&$requests): Response {
                $requests[] = (string) $request->getUri();

                return OAuthProviderFixture::json(['keys' => [OAuthProviderFixture::jwk()]]);
            },
        ]);
        $verifier = new GoogleIdTokenVerifier(OAuthProviderFixture::CLIENT_ID, OAuthProviderFixture::client($handler), new HttpFactory(), new ArrayAdapter());
        $token = OAuthProviderFixture::token(OAuthProviderFixture::claims());
        $verifier->verify($token, OAuthProviderFixture::NONCE);
        $verifier->verify($token, OAuthProviderFixture::NONCE);

        self::assertSame(['https://www.googleapis.com/oauth2/v3/certs'], $requests);
    }

    public function testGoogleRefreshesItsCachedKeysWhenTheSigningKeyChanges(): void
    {
        $rotated = OAuthProviderFixture::jwk();
        $rotated['kid'] = 'rotated-key';
        $handler = new MockHandler([
            OAuthProviderFixture::json(['keys' => [OAuthProviderFixture::jwk()]]),
            OAuthProviderFixture::json(['keys' => [$rotated]]),
        ]);
        $verifier = new GoogleIdTokenVerifier(OAuthProviderFixture::CLIENT_ID, OAuthProviderFixture::client($handler), new HttpFactory(), new ArrayAdapter());
        $verifier->verify(OAuthProviderFixture::token(OAuthProviderFixture::claims()), OAuthProviderFixture::NONCE);
        $token = OAuthProviderFixture::token(OAuthProviderFixture::claims(), 'rotated-key');

        self::assertSame('stable-google-subject', $verifier->verify($token, OAuthProviderFixture::NONCE)['sub']);
        self::assertCount(0, $handler);
    }

    public function testGoogleRejectsAnIdentityTokenUsingASymmetricAlgorithm(): void
    {
        $token = JWT::encode(OAuthProviderFixture::claims(), 'fixture-signing-secret-at-least-32-bytes', 'HS256', 'fixture-key');
        $this->expectException(\UnexpectedValueException::class);

        OAuthProviderFixture::googleVerifier()->verify($token, OAuthProviderFixture::NONCE);
    }

    public function testGoogleCannotBeConfiguredWithoutAnIdentityTokenVerifier(): void
    {
        $this->expectException(\InvalidArgumentException::class);

        new LeagueProvider('google', new Google(['clientId' => OAuthProviderFixture::CLIENT_ID, 'clientSecret' => FixtureValues::value('fixture', 'secret')]));
    }
}
