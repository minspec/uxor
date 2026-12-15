<?php

declare(strict_types=1);

namespace App\UXor\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Validates Google OIDC issuer, expiry, issued-at, nonce and subject claims. */
#[Exclude]
final class GoogleIdTokenClaims
{
    private const ISSUERS = ['https://accounts.google.com', 'accounts.google.com'];

    /** @param array<array-key, mixed> $claims */
    public static function assertValid(array $claims, string $nonce): void
    {
        $now = time();
        $exp = $claims['exp'] ?? null;
        $iat = $claims['iat'] ?? null;
        $tokenNonce = $claims['nonce'] ?? null;
        $sub = $claims['sub'] ?? null;

        if (
            !\in_array($claims['iss'] ?? null, self::ISSUERS, true)
            || !\is_int($exp) || $exp <= $now
            || !\is_int($iat) || $iat > $now
            || !\is_string($tokenNonce) || !hash_equals($nonce, $tokenNonce)
            || !\is_string($sub) || 1 !== preg_match('/^[\x21-\x7e]{1,255}$/D', $sub)
        ) {
            throw new \UnexpectedValueException('Google returned an invalid identity token.');
        }
    }
}
