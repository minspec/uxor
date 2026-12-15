<?php

declare(strict_types=1);

namespace App\UXor\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Normalizes raw OAuth provider profile fields into safe RemoteIdentity inputs. */
#[Exclude]
final class LeagueProfileMapper
{
    public static function validateVerifier(string $verifier): void
    {
        if (1 !== preg_match('/^[a-zA-Z0-9._~-]{43,128}$/D', $verifier)) {
            throw new \InvalidArgumentException('The sign-in verifier is invalid.');
        }
    }

    public static function subject(mixed $value): string
    {
        if ((!\is_string($value) && !\is_int($value)) || '' === (string) $value) {
            throw new \UnexpectedValueException('The provider account identifier is missing.');
        }

        return (string) $value;
    }

    public static function optionalString(mixed $value): ?string
    {
        return \is_string($value) && '' !== trim($value) ? $value : null;
    }

    /** @param array<mixed> $profile */
    public static function displayName(array $profile): string
    {
        return self::optionalString($profile['name'] ?? null)
            ?? self::optionalString($profile['login'] ?? null)
            ?? 'Member';
    }

    public static function avatarUrl(mixed $value): ?string
    {
        $url = self::optionalString($value);

        return null !== $url && AvatarUrlValidator::isValid($url) ? $url : null;
    }
}
