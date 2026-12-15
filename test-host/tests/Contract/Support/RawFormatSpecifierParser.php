<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

/**
 * Parses printf format strings into literal text and sequential `%s` argument segments for `|format`.
 *
 * @phpstan-type FormatSegment array{kind: 'text', text: string}|array{kind: 'arg', index: int}
 */
final class RawFormatSpecifierParser
{
    /** @return array{segments: list<FormatSegment>, argCount: int}|null */
    public static function parse(string $fmtText): ?array
    {
        $len = \strlen($fmtText);
        $argIdx = 0;
        $literalBuf = '';
        /** @var list<FormatSegment> $segments */
        $segments = [];

        for ($i = 0; $i < $len; ++$i) {
            if ('%' !== $fmtText[$i]) {
                $literalBuf .= $fmtText[$i];
                continue;
            }
            $next = $fmtText[$i + 1] ?? null;
            if ('%' === $next) {
                $literalBuf .= '%';
                ++$i;
                continue;
            }
            if ('s' !== $next) {
                return null;
            }
            if ('' !== $literalBuf) {
                $segments[] = ['kind' => 'text', 'text' => $literalBuf];
                $literalBuf = '';
            }
            $segments[] = ['kind' => 'arg', 'index' => $argIdx];
            ++$argIdx;
            ++$i;
        }
        if ('' !== $literalBuf) {
            $segments[] = ['kind' => 'text', 'text' => $literalBuf];
        }

        return ['segments' => $segments, 'argCount' => $argIdx];
    }
}
