<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Tracks whether collected HTML start-tag parts currently end inside an unquoted attribute value.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class HtmlUnquotedValueDetector
{
    /** @param list<TagPart> $parts */
    public static function isInsideUnquotedValue(array $parts): bool
    {
        $state = 'before_name';
        $quote = '';
        foreach ($parts as $part) {
            if ('text' !== $part['kind']) {
                $state = self::stepNonText($state);
                continue;
            }
            $len = \strlen($part['text']);
            for ($i = 0; $i < $len; ++$i) {
                [$state, $quote] = HtmlUnquotedStateTransition::step($state, $quote, $part['text'][$i]);
            }
        }

        return 'after_eq' === $state || 'unquoted_value' === $state;
    }

    private static function stepNonText(string $state): string
    {
        if ('after_eq' === $state || 'unquoted_value' === $state) {
            return 'unquoted_value';
        }

        return 'quoted_value' === $state ? 'quoted_value' : 'before_name';
    }
}
