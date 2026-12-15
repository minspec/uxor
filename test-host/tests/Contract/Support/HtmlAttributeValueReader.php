<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Reads quoted and unquoted HTML attribute value TagParts from an HtmlTagStream.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class HtmlAttributeValueReader
{
    /** @return list<TagPart> */
    public static function read(HtmlTagStream $stream): array
    {
        /** @var list<TagPart> $parts */
        $parts = [];
        $textBuf = '';
        $first = $stream->current();
        if ('char' === $first['kind'] && ('"' === $first['ch'] || "'" === $first['ch'])) {
            $quote = $first['ch'];
            ++$stream->pos;
            self::readQuoted($stream, $quote, $parts, $textBuf);
        } else {
            self::readUnquoted($stream, $parts, $textBuf);
        }
        if ('' !== $textBuf) {
            $parts[] = ['kind' => 'text', 'text' => $textBuf];
        }

        return $parts;
    }

    /** @param list<TagPart> $parts */
    private static function readQuoted(HtmlTagStream $stream, string $quote, array &$parts, string &$textBuf): void
    {
        while (!$stream->atEnd()) {
            if ($stream->isCurrentChar($quote)) {
                ++$stream->pos;

                return;
            }
            self::appendCurrent($stream, $parts, $textBuf);
        }
    }

    /** @param list<TagPart> $parts */
    private static function readUnquoted(HtmlTagStream $stream, array &$parts, string &$textBuf): void
    {
        while (!$stream->atEnd() && !$stream->isCurrentSpace()) {
            if ($stream->isCurrentChar('/') && $stream->pos + 1 === $stream->length) {
                ++$stream->pos;

                return;
            }
            self::appendCurrent($stream, $parts, $textBuf);
        }
    }

    /** @param list<TagPart> $parts */
    private static function appendCurrent(HtmlTagStream $stream, array &$parts, string &$textBuf): void
    {
        $item = $stream->current();
        ++$stream->pos;
        if ('char' === $item['kind']) {
            $textBuf .= $item['ch'];

            return;
        }
        if ('' !== $textBuf) {
            $parts[] = ['kind' => 'text', 'text' => $textBuf];
            $textBuf = '';
        }
        $parts[] = 'expr' === $item['kind']
            ? ['kind' => 'expr', 'node' => $item['node'], 'versions' => $item['versions']]
            : ['kind' => 'dynamic'];
    }
}
