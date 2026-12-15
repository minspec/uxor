<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Feeds coalesced HTML text and expression parts (expanded from `|raw` output) into the HTML tag scanner.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class HtmlPartsConsumer
{
    /** @param list<TagPart> $parts */
    public static function consume(array $parts, int $line, BranchState $branch, AuditRun $run): void
    {
        $coalesced = HtmlTagPartCoalescer::coalesce($parts);
        $count = \count($coalesced);
        for ($i = 0; $i < $count; ++$i) {
            $part = $coalesced[$i];
            if ('text' === $part['kind']) {
                HtmlTextConsumer::consume($part['text'], $line, $branch, $run);
                if (
                    null === $branch->openTag
                    && $i + 1 < $count
                    && 'text' !== $coalesced[$i + 1]['kind']
                    && 1 === preg_match('/<\/?[a-zA-Z]*\z/', $part['text'])
                ) {
                    $run->problems[] = \sprintf('%s:%d: dynamic HTML tag name inside |raw output cannot be verified safe', $run->templatePath, $line);
                }
                continue;
            }
            if (null !== $branch->openTag) {
                $branch->openTag->appendPart($part);
            }
        }
    }
}
