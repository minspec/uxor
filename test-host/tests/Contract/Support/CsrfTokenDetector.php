<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Detects whether an `<input>` start-tag combination represents a CSRF token field.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class CsrfTokenDetector
{
    private const KNOWN_NAMES = ['_token', '_csrf_token', 'csrf_token', 'authenticity_token'];

    /** @param InlineBranch $combo */
    public static function isCsrfTokenInput(array $combo): bool
    {
        if (self::hasCsrfController($combo['attributes']['data-controller'] ?? [])) {
            return true;
        }
        if (self::anyCallsCsrfToken($combo['attributes']['value'] ?? [])) {
            return true;
        }
        if (!self::isHiddenInput($combo['attributes']['type'] ?? [])) {
            return false;
        }

        return self::hasCsrfName($combo['attributes']['name'] ?? [])
            || array_any($combo['attributes']['value'] ?? [], AstCsrfIdentifierMatcher::partsMention(...));
    }

    /** @param list<list<TagPart>> $occurrences */
    private static function hasCsrfController(array $occurrences): bool
    {
        return array_any($occurrences, static function (array $parts): bool {
            $raw = HtmlTagPartHelper::staticAttributeValue($parts);

            return null !== $raw && 1 === preg_match('/(?:^|\s)csrf-protection(?:\s|$)/i', html_entity_decode($raw, \ENT_QUOTES | \ENT_HTML5, 'UTF-8'));
        });
    }

    /** @param list<list<TagPart>> $occurrences */
    private static function anyCallsCsrfToken(array $occurrences): bool
    {
        return array_any($occurrences, static fn (array $parts): bool => AstPatternMatcher::partsContainFunctionCall($parts, 'csrf_token'));
    }

    /** @param list<list<TagPart>> $occurrences */
    private static function isHiddenInput(array $occurrences): bool
    {
        return array_any($occurrences, static function (array $parts): bool {
            $raw = HtmlTagPartHelper::staticAttributeValue($parts);

            return null !== $raw && 'hidden' === strtolower(trim(html_entity_decode($raw, \ENT_QUOTES | \ENT_HTML5, 'UTF-8')));
        });
    }

    /** @param list<list<TagPart>> $occurrences */
    private static function hasCsrfName(array $occurrences): bool
    {
        return array_any($occurrences, static function (array $parts): bool {
            $raw = HtmlTagPartHelper::staticAttributeValue($parts);
            $decoded = null !== $raw ? strtolower(trim(html_entity_decode($raw, \ENT_QUOTES | \ENT_HTML5, 'UTF-8'))) : null;

            return \in_array($decoded, self::KNOWN_NAMES, true) || AstCsrfIdentifierMatcher::partsMention($parts);
        });
    }
}
