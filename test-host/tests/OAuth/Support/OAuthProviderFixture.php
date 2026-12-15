<?php

declare(strict_types=1);

namespace App\Tests\OAuth\Support;

use App\UXor\OAuth\GoogleIdTokenVerifier;
use Firebase\JWT\JWT;
use GuzzleHttp\Client;
use GuzzleHttp\Handler\MockHandler;
use GuzzleHttp\HandlerStack;
use GuzzleHttp\Psr7\HttpFactory;
use GuzzleHttp\Psr7\Response;
use Symfony\Component\Cache\Adapter\ArrayAdapter;

final class OAuthProviderFixture
{
    public const CLIENT_ID = 'test-client.apps.googleusercontent.com';
    public const NONCE = 'test-transaction-nonce';
    public const VERIFIER = 'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk';
    public const CALLBACK = 'https://application.example/oauth/google/check';

    private static string $privateKey = '';

    /** @var array<string, mixed>|null */
    private static ?array $jwk = null;

    /** @return array<string, mixed> */
    public static function jwk(): array
    {
        self::initKeys();
        \assert(null !== self::$jwk);

        return self::$jwk;
    }

    /** @return array<string, mixed> */
    public static function claims(): array
    {
        return [
            'iss' => 'https://accounts.google.com', 'aud' => self::CLIENT_ID,
            'sub' => 'stable-google-subject', 'iat' => time() - 60, 'exp' => time() + 3600,
            'nonce' => self::NONCE, 'email' => 'member@example.com', 'email_verified' => true, 'name' => 'Member',
        ];
    }

    /** @param array<string, mixed> $claims */
    public static function token(array $claims, string $kid = 'fixture-key'): string
    {
        self::initKeys();

        return JWT::encode($claims, self::$privateKey, 'RS256', $kid);
    }

    public static function googleVerifier(): GoogleIdTokenVerifier
    {
        $handler = new MockHandler([self::json(['keys' => [self::jwk()]])]);

        return new GoogleIdTokenVerifier(self::CLIENT_ID, self::client($handler), new HttpFactory(), new ArrayAdapter());
    }

    public static function client(MockHandler $handler): Client
    {
        return new Client(['handler' => HandlerStack::create($handler)]);
    }

    /** @param array<mixed> $data */
    public static function json(array $data): Response
    {
        return new Response(200, ['Content-Type' => 'application/json'], json_encode($data, JSON_THROW_ON_ERROR));
    }

    private static function initKeys(): void
    {
        if (null !== self::$jwk) {
            return;
        }
        $key = openssl_pkey_new(['private_key_type' => OPENSSL_KEYTYPE_RSA, 'private_key_bits' => 2048]);
        if (false === $key || !openssl_pkey_export($key, self::$privateKey)) {
            throw new \RuntimeException('Unable to create a local JWT test key.');
        }
        $details = openssl_pkey_get_details($key);
        $rsa = \is_array($details) ? ($details['rsa'] ?? null) : null;
        if (!\is_array($rsa) || !\is_string($rsa['n'] ?? null) || !\is_string($rsa['e'] ?? null)) {
            throw new \RuntimeException('Unable to read the local JWT test key.');
        }
        self::$jwk = [
            'kty' => 'RSA', 'kid' => 'fixture-key', 'use' => 'sig', 'alg' => 'RS256',
            'n' => JWT::urlsafeB64Encode($rsa['n']),
            'e' => JWT::urlsafeB64Encode($rsa['e']),
        ];
    }
}
