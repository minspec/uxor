<?php

declare(strict_types=1);

namespace App\UXor\OAuth;

use League\OAuth2\Client\Provider\AbstractProvider;
use League\OAuth2\Client\Token\AccessToken;
use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Maps verified Google ID-token claims and Facebook Graph profiles to RemoteIdentity values. */
#[Exclude]
final class LeagueIdentityResolver
{
    public static function google(
        #[\SensitiveParameter] AccessToken $token,
        ?GoogleIdTokenVerifier $verifier,
        string $nonce,
    ): RemoteIdentity {
        $idToken = $token->getValues()['id_token'] ?? null;
        if (!\is_string($idToken) || null === $verifier) {
            throw new \UnexpectedValueException('Google returned no identity token.');
        }
        $claims = $verifier->verify($idToken, $nonce);

        return (new RemoteIdentity(
            'google',
            LeagueProfileMapper::subject($claims['sub'] ?? null),
            LeagueProfileMapper::optionalString($claims['email'] ?? null),
            true === ($claims['email_verified'] ?? false),
            LeagueProfileMapper::displayName($claims),
        ))->withAvatarUrl(LeagueProfileMapper::avatarUrl($claims['picture'] ?? null));
    }

    public static function facebook(
        AbstractProvider $client,
        #[\SensitiveParameter] AccessToken $token,
    ): RemoteIdentity {
        // League's Facebook client authenticates /me using its HMAC appsecret_proof.
        $profile = $client->getResourceOwner($token)->toArray();
        $picture = $profile['picture']['data']['url'] ?? null;

        return (new RemoteIdentity(
            'facebook',
            LeagueProfileMapper::subject($profile['id'] ?? null),
            LeagueProfileMapper::optionalString($profile['email'] ?? null),
            false,
            LeagueProfileMapper::displayName($profile),
        ))->withAvatarUrl(LeagueProfileMapper::avatarUrl($picture));
    }
}
