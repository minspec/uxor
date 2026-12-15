<?php

declare(strict_types=1);

namespace App\UXor\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Validates HTTPS avatar URLs without credentials or empty host names. */
#[Exclude]
final class AvatarUrlValidator
{
    public static function isValid(string $url): bool
    {
        if (false === filter_var($url, FILTER_VALIDATE_URL)) {
            return false;
        }
        $parts = parse_url($url);
        $host = \is_array($parts) ? ($parts['host'] ?? null) : null;

        return false !== $parts
            && 'https' === ($parts['scheme'] ?? null)
            && \is_string($host)
            && '' !== $host
            && !isset($parts['user'])
            && !isset($parts['pass']);
    }

    public static function assertValid(?string $url): void
    {
        if (null !== $url && !self::isValid($url)) {
            throw new \InvalidArgumentException('The provider avatar URL must use HTTPS.');
        }
    }
}
