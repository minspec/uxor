<?php

namespace App\UXor\OAuth;

use League\OAuth2\Client\Provider\AbstractProvider;
use League\OAuth2\Client\Token\AccessToken;
use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Opinionated social-login adapters backed by League's maintained OAuth clients. */
#[Exclude]
final class LeagueProvider implements ProviderInterface
{
    private const SCOPES = [
        'github' => ['user:email'],
        'google' => ['openid', 'email', 'profile'],
        'facebook' => ['public_profile', 'email'],
    ];

    public function __construct(
        private readonly string $providerKey,
        private readonly AbstractProvider $client,
        private readonly ?GoogleIdTokenVerifier $googleVerifier = null,
    ) {
        if (!isset(self::SCOPES[$providerKey])) {
            throw new \InvalidArgumentException('The League adapter supports GitHub, Google and Facebook.');
        }
        if ('google' === $providerKey && null === $googleVerifier) {
            throw new \InvalidArgumentException('Google sign-in requires identity-token verification.');
        }
    }

    public function key(): string
    {
        return $this->providerKey;
    }

    public function authorizationUrl(string $state, string $verifier, string $nonce, string $redirectUri): string
    {
        if ('' === $state || '' === $nonce) {
            throw new \InvalidArgumentException('Sign-in needs a state and a nonce.');
        }
        $options = ['state' => $state, 'redirect_uri' => $redirectUri, 'scope' => self::SCOPES[$this->providerKey]];
        if ('facebook' !== $this->providerKey) {
            LeagueProfileMapper::validateVerifier($verifier);
            $options['code_challenge'] = rtrim(strtr(base64_encode(hash('sha256', $verifier, true)), '+/', '-_'), '=');
            $options['code_challenge_method'] = 'S256';
        }
        if ('google' === $this->providerKey) {
            $options['nonce'] = $nonce;
        }

        return $this->client->getAuthorizationUrl($options);
    }

    public function exchange(string $code, string $verifier, string $nonce, string $redirectUri): RemoteIdentity
    {
        if ('' === $code) {
            throw new \InvalidArgumentException('The provider authorization code is missing.');
        }
        $options = ['code' => $code, 'redirect_uri' => $redirectUri];
        if ('facebook' !== $this->providerKey) {
            LeagueProfileMapper::validateVerifier($verifier);
            $options['code_verifier'] = $verifier;
        }
        $token = $this->client->getAccessToken('authorization_code', $options);
        if (!$token instanceof AccessToken) {
            throw new \UnexpectedValueException('The provider returned an unsupported access token.');
        }

        return match ($this->providerKey) {
            'google' => LeagueIdentityResolver::google($token, $this->googleVerifier, $nonce),
            'github' => GitHubIdentityResolver::resolve($this->client, $token),
            default => LeagueIdentityResolver::facebook($this->client, $token),
        };
    }
}
