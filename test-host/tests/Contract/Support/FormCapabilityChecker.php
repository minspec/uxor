<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Checks whether an HTML form or submit control can submit via POST, and matches external `form="..."` targets.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 * @phpstan-import-type FormContext from TwigAstContractAnalyzer
 */
final class FormCapabilityChecker
{
    /** @param InlineBranch $combo */
    public static function isFormPostCapable(array $combo): bool
    {
        return $combo['hasDynamicAttributeName']
            || (isset($combo['attributes']['method']) && self::anyMethodPostCapable($combo['attributes']['method']));
    }

    /** @param list<list<TagPart>> $occurrences */
    public static function anyMethodPostCapable(array $occurrences): bool
    {
        return array_any($occurrences, static fn (array $parts): bool => !self::isProvablyNonPostMethod($parts));
    }

    /** @param list<TagPart> $parts */
    public static function isProvablyNonPostMethod(array $parts): bool
    {
        $static = HtmlTagPartHelper::staticAttributeValue($parts);
        if (null === $static) {
            return false;
        }
        $decoded = strtolower(trim(html_entity_decode($static, \ENT_QUOTES | \ENT_HTML5, 'UTF-8')));

        return 'get' === $decoded || 'dialog' === $decoded;
    }

    /**
     * @param InlineBranch $combo
     * @param FormContext $enclosingForm
     */
    public static function formTargetMatchesEnclosing(array $combo, array $enclosingForm): bool
    {
        if (!isset($combo['attributes']['form'])) {
            return true;
        }
        if (null === $enclosingForm['id'] || 1 !== \count($combo['attributes']['form'])) {
            return false;
        }
        $rawTarget = HtmlTagPartHelper::staticAttributeValue($combo['attributes']['form'][0]);

        return null !== $rawTarget
            && trim(html_entity_decode($rawTarget, \ENT_QUOTES | \ENT_HTML5, 'UTF-8')) === $enclosingForm['id'];
    }

    /** @param array<array-key, list<list<TagPart>>> $baseAttributes */
    public static function extractStaticFormId(array $baseAttributes): ?string
    {
        if (!isset($baseAttributes['id']) || 1 !== \count($baseAttributes['id'])) {
            return null;
        }
        $rawId = HtmlTagPartHelper::staticAttributeValue($baseAttributes['id'][0]);
        if (null === $rawId) {
            return null;
        }
        $decoded = trim(html_entity_decode($rawId, \ENT_QUOTES | \ENT_HTML5, 'UTF-8'));

        return '' === $decoded ? null : $decoded;
    }
}
