<?php

declare(strict_types=1);

namespace App\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Validates raw session entries representing offline OAuth fixture authorizations and grants.
 *
 * @phpstan-import-type AuthorizationRecord from FixtureGrantStore
 * @phpstan-import-type GrantRecord from FixtureGrantStore
 */
#[Exclude]
final class FixtureGrantParser
{
    /** @return AuthorizationRecord|null */
    public static function parseAuthorization(mixed $entry): ?array
    {
        if (!\is_array($entry) || !\is_int($entry['expires'] ?? null)) {
            return null;
        }
        $fields = self::extractNonEmptyStrings($entry, ['provider', 'state', 'challenge', 'nonce', 'redirect']);
        if (null === $fields) {
            return null;
        }

        return [
            'provider' => $fields['provider'],
            'state' => $fields['state'],
            'challenge' => $fields['challenge'],
            'nonce' => $fields['nonce'],
            'redirect' => $fields['redirect'],
            'expires' => $entry['expires'],
        ];
    }

    /** @return GrantRecord|null */
    public static function parseGrant(mixed $entry): ?array
    {
        $auth = self::parseAuthorization($entry);
        if (null === $auth || !\is_array($entry) || !\is_string($entry['scenario'] ?? null)) {
            return null;
        }

        return $auth + ['scenario' => $entry['scenario']];
    }

    /**
     * @param array<array-key, mixed> $entry
     * @param list<string> $keys
     * @return array<string, string>|null
     */
    private static function extractNonEmptyStrings(array $entry, array $keys): ?array
    {
        $out = [];
        foreach ($keys as $key) {
            $value = $entry[$key] ?? null;
            if (!\is_string($value) || '' === $value) {
                return null;
            }
            $out[$key] = $value;
        }

        return $out;
    }
}
