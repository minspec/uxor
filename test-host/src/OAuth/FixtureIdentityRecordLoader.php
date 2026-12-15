<?php

declare(strict_types=1);

namespace App\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;
use Symfony\Component\HttpFoundation\Session\SessionInterface;

/**
 * Loads and validates OAuth fixture linked-identity records from session storage.
 *
 * @phpstan-import-type FixtureIdentityRecord from FixtureSessionRecords
 */
#[Exclude]
final class FixtureIdentityRecordLoader
{
    /** @return array<string, FixtureIdentityRecord> */
    public static function load(SessionInterface $session): array
    {
        $raw = $session->get(FixtureSessionRecords::IDENTITIES);
        if (!\is_array($raw)) {
            return self::defaults();
        }

        /** @var array<string, FixtureIdentityRecord> $identities */
        $identities = [];
        foreach ($raw as $key => $record) {
            if (!\is_string($key) || !\is_array($record)) {
                continue;
            }
            $parsed = self::parseRecord($record);
            if (null !== $parsed) {
                $identities[$key] = $parsed;
            }
        }

        return $identities;
    }

    /**
     * @param array<array-key, mixed> $record
     * @return FixtureIdentityRecord|null
     */
    private static function parseRecord(array $record): ?array
    {
        $user = $record['user'] ?? null;
        $provider = $record['provider'] ?? null;
        $subject = $record['subject'] ?? null;
        $name = $record['name'] ?? null;
        if (!\is_string($user) || !\is_string($provider) || !\is_string($subject) || !\is_string($name)) {
            return null;
        }

        return ['user' => $user, 'provider' => $provider, 'subject' => $subject, 'name' => $name];
    }

    /** @return array<string, FixtureIdentityRecord> */
    private static function defaults(): array
    {
        $defaults = [];
        foreach (['github', 'google', 'facebook'] as $provider) {
            $defaults[FixtureSessionRecords::identityKey($provider, 'existing-'.$provider)] = [
                'user' => 'oauth-fixture:existing',
                'provider' => $provider,
                'subject' => 'existing-'.$provider,
                'name' => 'Existing account',
            ];
        }

        return $defaults;
    }
}
