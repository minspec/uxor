<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Determines direct Composer packages required by a template's Twig AST features.
 *
 * @phpstan-import-type TemplateDependencies from TwigAstContractAnalyzer
 */
final class ManifestComposerRequirements
{
    /** @var list<string> */
    private const array TAILWIND_NAMES = ['tailwind_classes', 'tailwind_merge'];

    /** @var list<string> */
    private const array INTL_NAMES = ['format_date', 'format_datetime', 'format_time', 'format_number', 'format_currency'];

    /**
     * @param TemplateDependencies $deps
     * @return list<string>
     */
    public static function collect(array $deps, string $templatePath, bool $hasNonIconComponent): array
    {
        /** @var array<string, true> $required */
        $required = [];

        if (\in_array('html_cva', $deps['functions'], true) || \in_array('cva', $deps['functions'], true)) {
            $required['twig/html-extra'] = true;
            $required['twig/extra-bundle'] = true;
        }
        if (\in_array('ux_icon', $deps['functions'], true) || \in_array('ux:icon', $deps['components'], true)) {
            $required['symfony/ux-icons'] = true;
        }
        if (self::usesAny($deps, self::TAILWIND_NAMES)) {
            $required['tales-from-a-dev/twig-tailwind-extra'] = true;
        }
        if (self::usesAny($deps, self::INTL_NAMES)) {
            $required['twig/intl-extra'] = true;
            $required['twig/extra-bundle'] = true;
        }
        $normalized = '/'.str_replace('\\', '/', $templatePath);
        if (str_contains($normalized, '/templates/components/') && ($deps['hasProps'] || $hasNonIconComponent)) {
            $required['symfony/ux-twig-component'] = true;
        }

        $list = array_keys($required);
        sort($list);

        return $list;
    }

    /**
     * @param TemplateDependencies $deps
     * @param list<string> $names
     */
    private static function usesAny(array $deps, array $names): bool
    {
        return array_any(
            $names,
            static fn (string $name): bool => \in_array($name, $deps['filters'], true) || \in_array($name, $deps['functions'], true),
        );
    }
}
