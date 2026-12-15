<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Coalesces adjacent text TagParts and checks trailing word-boundary characters.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class HtmlTagPartCoalescer
{
    /**
     * @param list<TagPart> $parts
     * @return list<TagPart>
     */
    public static function coalesce(array $parts): array
    {
        /** @var list<TagPart> $out */
        $out = [];
        $textBuf = '';
        foreach ($parts as $part) {
            if ('text' === $part['kind']) {
                $textBuf .= $part['text'];
                continue;
            }
            if ('' !== $textBuf) {
                $out[] = ['kind' => 'text', 'text' => $textBuf];
                $textBuf = '';
            }
            $out[] = $part;
        }
        if ('' !== $textBuf) {
            $out[] = ['kind' => 'text', 'text' => $textBuf];
        }

        return $out;
    }

    /** @param list<TagPart> $parts */
    public static function endsMidWord(array $parts): bool
    {
        $last = $parts[\count($parts) - 1] ?? null;
        if (null === $last || 'text' !== $last['kind'] || '' === $last['text']) {
            return false;
        }
        $ch = $last['text'][\strlen($last['text']) - 1];

        return !ctype_space($ch) && '"' !== $ch && "'" !== $ch && '/' !== $ch;
    }
}
