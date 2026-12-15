<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Node;

/**
 * Scans an HTML attribute name from an HtmlTagStream while collecting dynamic name expressions.
 */
final class HtmlAttributeNameReader
{
    /**
     * @param list<Node> $dynamicExprs
     * @return array{string, bool}
     */
    public static function read(HtmlTagStream $stream, bool &$hasDynamicName, array &$dynamicExprs): array
    {
        $name = '';
        $interrupted = false;
        while (!$stream->atEnd()) {
            $item = $stream->current();
            if ('char' !== $item['kind']) {
                $hasDynamicName = true;
                $interrupted = true;
                if ('expr' === $item['kind']) {
                    $dynamicExprs[] = $item['node'];
                }
                ++$stream->pos;
                continue;
            }
            if (ctype_space($item['ch']) || '=' === $item['ch'] || '/' === $item['ch']) {
                break;
            }
            $name .= $item['ch'];
            ++$stream->pos;
        }

        return [$name, $interrupted];
    }
}
