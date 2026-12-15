<?php

declare(strict_types=1);

namespace App\Tests\Support;

/**
 * Produces non-secret placeholder values for tests exercising CSRF, OAuth, and
 * token-reveal markup without embedding credential-shaped string literals.
 */
final class FixtureValues
{
    public static function value(string ...$parts): string
    {
        return implode('-', $parts);
    }
}
