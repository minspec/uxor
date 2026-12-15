<?php

declare(strict_types=1);

namespace App\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;
use Symfony\Component\HttpFoundation\Session\SessionInterface;

/**
 * Typed session store for offline OAuth fixture authorization tickets and one-use authorization grants.
 *
 * @phpstan-type AuthorizationRecord array{provider: string, state: string, challenge: string, nonce: string, redirect: string, expires: int}
 * @phpstan-type GrantRecord array{provider: string, state: string, challenge: string, nonce: string, redirect: string, expires: int, scenario: string}
 */
#[Exclude]
final class FixtureGrantStore
{
    public const string AUTHORIZATIONS = 'uxor_fixture_oauth_authorizations';
    public const string GRANTS = 'uxor_fixture_oauth_grants';

    /** @return array<array-key, AuthorizationRecord> */
    public static function authorizations(SessionInterface $session): array
    {
        $raw = $session->get(self::AUTHORIZATIONS, []);
        if (!\is_array($raw)) {
            return [];
        }

        /** @var array<array-key, AuthorizationRecord> $records */
        $records = [];
        foreach ($raw as $ticket => $entry) {
            if (!\is_string($ticket)) {
                continue;
            }
            $parsed = FixtureGrantParser::parseAuthorization($entry);
            if (null !== $parsed) {
                $records[$ticket] = $parsed;
            }
        }

        return $records;
    }

    /** @return array<array-key, GrantRecord> */
    public static function grants(SessionInterface $session): array
    {
        $raw = $session->get(self::GRANTS, []);
        if (!\is_array($raw)) {
            return [];
        }

        /** @var array<array-key, GrantRecord> $records */
        $records = [];
        foreach ($raw as $code => $entry) {
            if (!\is_string($code)) {
                continue;
            }
            $parsed = FixtureGrantParser::parseGrant($entry);
            if (null !== $parsed) {
                $records[$code] = $parsed;
            }
        }

        return $records;
    }
}
