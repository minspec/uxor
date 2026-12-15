<?php

namespace App\UXor\OAuth;

use Firebase\JWT\CachedKeySet;
use Firebase\JWT\JWT;
use Psr\Cache\CacheItemPoolInterface;
use Psr\Http\Client\ClientInterface;
use Psr\Http\Message\RequestFactoryInterface;
use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Google's pinned key endpoint and OIDC claims; JWT signature checks belong to the library. */
#[Exclude]
final class GoogleIdTokenVerifier
{
    private const JWKS_URI = 'https://www.googleapis.com/oauth2/v3/certs';

    public function __construct(
        private readonly string $clientId,
        private readonly ClientInterface $httpClient,
        private readonly RequestFactoryInterface $requestFactory,
        private readonly CacheItemPoolInterface $cache,
    ) {
        if ('' === trim($clientId)) {
            throw new \InvalidArgumentException('Google sign-in needs its client identifier.');
        }
    }

    /** @return array<array-key, mixed> */
    public function verify(#[\SensitiveParameter] string $idToken, string $nonce): array
    {
        if ('' === $idToken || '' === $nonce) {
            throw new \UnexpectedValueException('Google sign-in needs an identity token and its nonce.');
        }

        // A fresh key set on each call observes the shared cache expiry in long-running workers.
        // The library refreshes unknown keys and limits refresh requests; the URI never comes from token data.
        $keys = new CachedKeySet(self::JWKS_URI, $this->httpClient, $this->requestFactory, $this->cache, 3600, true, 'RS256');
        $headers = new \stdClass();
        $claims = (array) JWT::decode($idToken, $keys, $headers);
        if ('RS256' !== ($headers->alg ?? null) || !$this->matchesAudience($claims)) {
            throw new \UnexpectedValueException('Google returned an invalid identity token.');
        }
        GoogleIdTokenClaims::assertValid($claims, $nonce);

        return $claims;
    }

    /** @param array<array-key, mixed> $claims */
    private function matchesAudience(array $claims): bool
    {
        $audience = $claims['aud'] ?? null;
        $valid = \is_string($audience)
            ? hash_equals($this->clientId, $audience)
            : (\is_array($audience) && \in_array($this->clientId, $audience, true));
        if (!$valid || (\is_array($audience) && \count($audience) > 1 && !isset($claims['azp']))) {
            return false;
        }
        if (!isset($claims['azp'])) {
            return true;
        }

        return \is_string($claims['azp']) && hash_equals($this->clientId, $claims['azp']);
    }
}
