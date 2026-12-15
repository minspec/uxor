<?php

declare(strict_types=1);

namespace App\UXor\OAuth;

use League\OAuth2\Client\Provider\AbstractProvider;
use League\OAuth2\Client\Provider\Exception\IdentityProviderException;
use League\OAuth2\Client\Token\AccessToken;
use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Fetches GitHub's /user and /user/emails resources to preserve primary/verified email flags. */
#[Exclude]
final class GitHubIdentityResolver
{
    public static function resolve(AbstractProvider $client, #[\SensitiveParameter] AccessToken $token): RemoteIdentity
    {
        $url = $client->getResourceOwnerDetailsUrl($token);
        $profile = $client->getParsedResponse($client->getAuthenticatedRequest('GET', $url, $token));
        if (!\is_array($profile)) {
            throw new \UnexpectedValueException('GitHub returned an invalid profile.');
        }
        $email = self::verifiedPrimaryEmail($client, $url, $token);

        return (new RemoteIdentity(
            'github',
            LeagueProfileMapper::subject($profile['id'] ?? null),
            $email,
            null !== $email,
            LeagueProfileMapper::displayName($profile),
        ))->withAvatarUrl(LeagueProfileMapper::avatarUrl($profile['avatar_url'] ?? null));
    }

    private static function verifiedPrimaryEmail(
        AbstractProvider $client,
        string $profileUrl,
        #[\SensitiveParameter] AccessToken $token,
    ): ?string {
        try {
            $addresses = $client->getParsedResponse($client->getAuthenticatedRequest('GET', $profileUrl.'/emails', $token));
        } catch (IdentityProviderException $exception) {
            // Identity remains usable when the user withheld the email permission.
            if (\in_array($exception->getCode(), [403, 404], true)) {
                return null;
            }

            throw $exception;
        }
        if (!\is_array($addresses)) {
            throw new \UnexpectedValueException('GitHub returned invalid email addresses.');
        }
        foreach ($addresses as $address) {
            if (\is_array($address) && true === ($address['verified'] ?? false) && true === ($address['primary'] ?? false)) {
                return LeagueProfileMapper::optionalString($address['email'] ?? null);
            }
        }

        return null;
    }
}
