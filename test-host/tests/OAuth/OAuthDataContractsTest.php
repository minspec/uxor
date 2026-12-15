<?php

declare(strict_types=1);

namespace App\Tests\OAuth;

use App\UXor\OAuth\GoogleIdTokenVerifier;
use App\UXor\OAuth\OAuthAttempt;
use App\UXor\OAuth\OAuthAttemptStore;
use App\UXor\OAuth\OAuthChallenge;
use App\UXor\OAuth\OAuthIntent;
use App\UXor\OAuth\RemoteIdentity;
use Firebase\JWT\JWT;
use GuzzleHttp\Client;
use GuzzleHttp\Handler\MockHandler;
use GuzzleHttp\HandlerStack;
use GuzzleHttp\Psr7\HttpFactory;
use GuzzleHttp\Psr7\Response;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\TestCase;
use Symfony\Component\Cache\Adapter\ArrayAdapter;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\HttpFoundation\Session\Session;
use Symfony\Component\HttpFoundation\Session\Storage\MockArraySessionStorage;

/** Key-preservation and avatar host contracts for OAuth attempts, Google ID tokens and RemoteIdentity. */
final class OAuthDataContractsTest extends TestCase
{
    private const CLIENT_ID = 'test-client.apps.googleusercontent.com';
    private const NONCE = 'test-transaction-nonce';

    public function testAttemptStorePreservesNamedAndNumericKeysAcrossEvictionAndDiscardsInvalidRecords(): void
    {
        $session = new Session(new MockArraySessionStorage());
        $request = new Request();
        $request->setSession($session);
        $requests = new RequestStack();
        $requests->push($request);
        $store = new OAuthAttemptStore($requests);

        $expiresAt = time() + 600;
        $attempt = static fn (string $state): OAuthAttempt => new OAuthAttempt(
            'github',
            new OAuthChallenge($state, 'v', 'n'),
            new OAuthIntent('login', '/t/'.$state, null),
            $expiresAt,
        );
        $session->set('_uxor_oauth_attempts', [
            'oldest' => $attempt('oldest'),
            '42' => $attempt('42'),
            '007' => $attempt('007'),
            '100' => $attempt('100'),
            'named-a' => $attempt('named-a'),
            'named-b' => $attempt('named-b'),
            'named-c' => $attempt('named-c'),
            'named-d' => $attempt('named-d'),
            'junk-string' => 'not-an-attempt',
            999 => 12345,
        ]);

        $fresh = $store->begin('github', '/fresh');

        foreach (['42', '007', '100', 'named-a', 'named-b', 'named-c', 'named-d'] as $state) {
            self::assertSame('/t/'.$state, $store->consume($state, 'github')->target);
        }
        self::assertSame('/fresh', $store->consume($fresh->state, 'github')->target);
        self::assertSame([], $session->get('_uxor_oauth_attempts'));
    }

    public function testGoogleIdTokenVerifierPreservesNamedAndNumericClaimKeys(): void
    {
        $key = openssl_pkey_new(['private_key_type' => OPENSSL_KEYTYPE_RSA, 'private_key_bits' => 2048]);
        self::assertNotFalse($key);
        $privateKey = '';
        self::assertTrue(openssl_pkey_export($key, $privateKey));
        $details = openssl_pkey_get_details($key);
        self::assertIsArray($details);
        self::assertIsArray($details['rsa'] ?? null);
        $rsa = $details['rsa'];
        self::assertIsString($rsa['n'] ?? null);
        self::assertIsString($rsa['e'] ?? null);
        $jwk = [
            'kty' => 'RSA',
            'kid' => 'fixture-key',
            'use' => 'sig',
            'alg' => 'RS256',
            'n' => JWT::urlsafeB64Encode($rsa['n']),
            'e' => JWT::urlsafeB64Encode($rsa['e']),
        ];
        $claims = [
            'iss' => 'https://accounts.google.com',
            'aud' => self::CLIENT_ID,
            'sub' => 'stable-google-subject',
            'iat' => time() - 60,
            'exp' => time() + 3600,
            'nonce' => self::NONCE,
            '42' => 'forty-two',
            '007' => 'bond',
            '100' => 'hundred',
        ];
        $token = JWT::encode($claims, $privateKey, 'RS256', 'fixture-key');
        $handler = new MockHandler([
            new Response(200, ['Content-Type' => 'application/json'], json_encode(['keys' => [$jwk]], JSON_THROW_ON_ERROR)),
        ]);
        $verifier = new GoogleIdTokenVerifier(
            self::CLIENT_ID,
            new Client(['handler' => HandlerStack::create($handler)]),
            new HttpFactory(),
            new ArrayAdapter(),
        );

        $verified = $verifier->verify($token, self::NONCE);

        self::assertSame('stable-google-subject', $verified['sub']);
        self::assertSame('forty-two', $verified[42]);
        self::assertSame('bond', $verified['007']);
        self::assertSame('hundred', $verified[100]);
    }

    public function testRemoteIdentityAvatarUrlAcceptsNullAndValidHttpsUrls(): void
    {
        $base = new RemoteIdentity('github', '42', null, false, 'Member');
        self::assertNull($base->avatarUrl);

        $withAvatar = $base->withAvatarUrl('https://cdn.example/avatar.png');
        self::assertNull($base->avatarUrl);
        self::assertSame('https://cdn.example/avatar.png', $withAvatar->avatarUrl);
        self::assertNull($withAvatar->withAvatarUrl(null)->avatarUrl);
    }

    /** @return iterable<string, array{string}> */
    public static function invalidAvatarUrls(): iterable
    {
        yield 'empty string' => [''];
        yield 'missing host' => ['https://'];
        yield 'empty host with path' => ['https:///avatar.png'];
        yield 'http scheme' => ['http://cdn.example/avatar.png'];
        yield 'userinfo in url' => ['https://user@cdn.example/avatar.png'];
    }

    #[DataProvider('invalidAvatarUrls')]
    public function testRemoteIdentityRejectsInvalidAvatarUrls(string $url): void
    {
        $identity = new RemoteIdentity('github', '42', null, false, 'Member');
        $this->expectException(\InvalidArgumentException::class);

        $identity->withAvatarUrl($url);
    }
}
