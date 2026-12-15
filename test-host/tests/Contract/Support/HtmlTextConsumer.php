<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\OpenTag;

/**
 * Scans HTML text chunks for `<form>`, `</form>`, `<button>`, and `<input>` start/close tags.
 */
final class HtmlTextConsumer
{
    public static function consume(string $text, int $line, BranchState $branch, AuditRun $run): void
    {
        $len = \strlen($text);
        $offset = 0;

        while ($offset < $len) {
            if (null === $branch->openTag) {
                $offset = self::scanForTagStart($text, $line, $offset, $branch);
                if (null === $offset) {
                    return;
                }
                continue;
            }
            $next = $branch->openTag->consumeText($text, $offset);
            if (null === $next) {
                return;
            }
            FormTagFinalizer::finish($branch->openTag, $branch, $run);
            $branch->openTag = null;
            $offset = $next;
        }
    }

    private static function scanForTagStart(string $text, int $line, int $offset, BranchState $branch): ?int
    {
        if (1 !== preg_match('/<(\/form\s*>|(form|button|input)(?=[\s\/>]|$))/i', $text, $match, \PREG_OFFSET_CAPTURE, $offset)) {
            return null;
        }
        $matchStart = $match[0][1];
        $nextOffset = $matchStart + \strlen($match[0][0]);
        if ('/' === $match[1][0][0]) {
            if ([] !== $branch->formStack) {
                array_pop($branch->formStack);
            }

            return $nextOffset;
        }
        if (isset($match[2])) {
            $tagName = strtolower($match[2][0]);
            if ('form' === $tagName || 'button' === $tagName || 'input' === $tagName) {
                $lineOffset = substr_count(substr($text, 0, $matchStart), "\n");
                $branch->openTag = new OpenTag($tagName, $line + $lineOffset);
            }
        }

        return $nextOffset;
    }
}
