<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Extracts static text and whitespace-trimmed subsets from list<TagPart>.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class HtmlTagPartHelper
{
    /** @param list<TagPart>|null $parts */
    public static function staticAttributeValue(?array $parts): ?string
    {
        return (null === $parts || [] === $parts) ? null : self::extractStaticText($parts);
    }

    /** @param list<TagPart> $parts */
    public static function extractStaticText(array $parts): ?string
    {
        $out = '';
        foreach ($parts as $part) {
            if ('text' !== $part['kind']) {
                return null;
            }
            $out .= $part['text'];
        }

        return $out;
    }

    /**
     * @param list<TagPart> $parts
     * @return list<TagPart>
     */
    public static function trimStaticWhitespaceTokens(array $parts): array
    {
        return array_values(array_filter(
            $parts,
            static fn (array $part): bool => 'text' !== $part['kind'] || '' !== trim($part['text']),
        ));
    }

    /** @param list<TagPart> $parts */
    public static function rawPartsContainText(array $parts): bool
    {
        return array_any(
            $parts,
            static fn (array $part): bool => 'text' === $part['kind'] && '' !== $part['text'],
        );
    }
}
