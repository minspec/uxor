<?php

declare(strict_types=1);

namespace App\UXor\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Validates RemoteIdentity invariants without exposing mutable validation state. */
#[Exclude]
final class RemoteIdentityValidator
{
    public static function validateCore(RemoteIdentity $identity): void
    {
        if (1 !== preg_match('/^[a-z][a-z0-9_-]{0,31}$/D', $identity->provider)) {
            throw new \InvalidArgumentException('The provider key is invalid.');
        }
        if ('' === $identity->subject || \strlen($identity->subject) > 255 || 1 === preg_match('/[\x00-\x1f\x7f]/', $identity->subject)) {
            throw new \InvalidArgumentException('The provider account identifier is invalid.');
        }
        self::validateEmail($identity->email, $identity->emailVerified);
        if ('' === trim($identity->displayName) || \strlen($identity->displayName) > 1024 || 1 !== preg_match('/^[^\x00-\x1f\x7f]+$/uD', $identity->displayName)) {
            throw new \InvalidArgumentException('The provider display name is invalid.');
        }
    }

    public static function validateAvatarUrl(?string $avatarUrl): void
    {
        AvatarUrlValidator::assertValid($avatarUrl);
    }

    private static function validateEmail(?string $email, bool $emailVerified): void
    {
        if (null !== $email && (\strlen($email) > 254 || false === filter_var($email, FILTER_VALIDATE_EMAIL))) {
            throw new \InvalidArgumentException('The provider email address is invalid.');
        }
        if ($emailVerified && null === $email) {
            throw new \InvalidArgumentException('A verified email address must be present.');
        }
    }
}
