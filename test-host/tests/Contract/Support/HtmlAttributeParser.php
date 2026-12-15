<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Node;

/**
 * Parses HTML start-tag attributes from TagParts while tracking dynamic attribute names and expressions.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 * @phpstan-import-type ParsedAttributes from TwigAstContractAnalyzer
 */
final class HtmlAttributeParser
{
    /**
     * @param list<TagPart> $parts
     * @return ParsedAttributes
     */
    public static function parse(array $parts): array
    {
        $stream = HtmlTagStream::fromParts($parts);
        /** @var array<array-key, list<list<TagPart>>> $attributes */
        $attributes = [];
        $hasDynamicName = false;
        /** @var list<Node> $dynamicExprs */
        $dynamicExprs = [];

        while (true) {
            $stream->skipSpacesAndSlashes();
            if ($stream->atEnd()) {
                break;
            }
            if (self::consumeLeadingDynamic($stream, $hasDynamicName, $dynamicExprs)) {
                continue;
            }
            [$name, $interrupted] = HtmlAttributeNameReader::read($stream, $hasDynamicName, $dynamicExprs);
            if ('' === $name && !$interrupted) {
                ++$stream->pos;
                continue;
            }
            self::recordAttribute($stream, strtolower($name), $interrupted, $attributes);
        }

        return [
            'attributes' => $attributes,
            'hasDynamicAttributeName' => $hasDynamicName,
            'dynamicAttributeExpressions' => $dynamicExprs,
        ];
    }

    /** @param list<Node> $dynamicExprs */
    private static function consumeLeadingDynamic(HtmlTagStream $stream, bool &$hasDynamicName, array &$dynamicExprs): bool
    {
        $item = $stream->current();
        if ('char' === $item['kind']) {
            return false;
        }
        $hasDynamicName = true;
        if ('expr' === $item['kind']) {
            $dynamicExprs[] = $item['node'];
        }
        ++$stream->pos;

        return true;
    }

    /** @param array<array-key, list<list<TagPart>>> $attributes */
    private static function recordAttribute(HtmlTagStream $stream, string $attrName, bool $interrupted, array &$attributes): void
    {
        $stream->skipSpaces();
        if (!$stream->isCurrentChar('=')) {
            if (!$interrupted) {
                $attributes[$attrName][] = [];
            }

            return;
        }
        ++$stream->pos;
        $stream->skipSpaces();
        $valueParts = $stream->atEnd() ? [] : HtmlAttributeValueReader::read($stream);
        if (!$interrupted) {
            $attributes[$attrName][] = $valueParts;
        }
    }
}
