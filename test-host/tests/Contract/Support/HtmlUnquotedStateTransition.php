<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

/**
 * Single-character state transition table for HtmlUnquotedValueDetector.
 */
final class HtmlUnquotedStateTransition
{
    /** @return array{string, string} */
    public static function step(string $state, string $quote, string $ch): array
    {
        return match ($state) {
            'quoted_value' => [$ch === $quote ? 'before_name' : 'quoted_value', $quote],
            'before_name' => [!ctype_space($ch) && '/' !== $ch && '=' !== $ch ? 'name' : 'before_name', $quote],
            'name' => [self::fromName($ch), $quote],
            'after_name' => [self::fromAfterName($ch), $quote],
            'after_eq' => self::fromAfterEq($quote, $ch),
            default => [ctype_space($ch) ? 'before_name' : 'unquoted_value', $quote],
        };
    }

    private static function fromName(string $ch): string
    {
        if ('=' === $ch) {
            return 'after_eq';
        }
        if (ctype_space($ch)) {
            return 'after_name';
        }

        return '/' === $ch ? 'before_name' : 'name';
    }

    private static function fromAfterName(string $ch): string
    {
        if ('=' === $ch) {
            return 'after_eq';
        }

        return (!ctype_space($ch) && '/' !== $ch) ? 'name' : 'after_name';
    }

    /** @return array{string, string} */
    private static function fromAfterEq(string $quote, string $ch): array
    {
        if (ctype_space($ch)) {
            return ['after_eq', $quote];
        }
        if ('"' === $ch || "'" === $ch) {
            return ['quoted_value', $ch];
        }

        return ['unquoted_value', $quote];
    }
}
