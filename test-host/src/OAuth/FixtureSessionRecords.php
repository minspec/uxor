<?php

declare(strict_types=1);

namespace App\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;
use Symfony\Component\HttpFoundation\Session\SessionInterface;

/**
 * Typed session reader/writer for OAuth fixture users and linked provider identities.
 *
 * @phpstan-type FixtureUserRecord array{email: string, name: string}
 * @phpstan-type FixtureIdentityRecord array{user: string, provider: string, subject: string, name: string}
 */
#[Exclude]
final class FixtureSessionRecords
{
    public const string USERS = 'uxor_fixture_oauth_users';
    public const string IDENTITIES = 'uxor_fixture_oauth_identities';

    public static function identityKey(string $provider, string $subject): string
    {
        return $provider.':'.$subject;
    }

    /** @return array<string, FixtureUserRecord> */
    public static function users(SessionInterface $session): array
    {
        $raw = $session->get(self::USERS);
        if (!\is_array($raw)) {
            return ['oauth-fixture:existing' => ['email' => 'existing@example.test', 'name' => 'Existing account']];
        }

        /** @var array<string, FixtureUserRecord> $users */
        $users = [];
        foreach ($raw as $identifier => $record) {
            if (\is_string($identifier) && \is_array($record) && \is_string($record['email'] ?? null) && \is_string($record['name'] ?? null)) {
                $users[$identifier] = ['email' => $record['email'], 'name' => $record['name']];
            }
        }

        return $users;
    }

    /** @return array<string, FixtureIdentityRecord> */
    public static function identities(SessionInterface $session): array
    {
        return FixtureIdentityRecordLoader::load($session);
    }
}
