<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Accumulates Twig template dependencies discovered during AST inspection.
 *
 * @phpstan-import-type IncludeRef from TwigAstContractAnalyzer
 * @phpstan-import-type TemplateDependencies from TwigAstContractAnalyzer
 */
final class DependencyAccumulator
{
    /** @var array<string, true> */
    public array $functions = [];

    /** @var array<string, true> */
    public array $filters = [];

    public bool $hasProps = false;

    /** @var array<string, true> */
    public array $extends = [];

    /** @var array<string, true> */
    public array $uses = [];

    /** @var array<string, true> */
    public array $embeds = [];

    /** @var array<string, true> */
    public array $formThemes = [];

    /** @var array<string, IncludeRef> */
    public array $includesByKey = [];

    /** @var array<int|string, true> */
    public array $embedIndices = [];

    public function addInclude(string $template, bool $ignoreMissing): void
    {
        $key = $template.'|'.($ignoreMissing ? '1' : '0');
        $this->includesByKey[$key] = ['template' => $template, 'ignoreMissing' => $ignoreMissing];
    }

    /** @return TemplateDependencies */
    public function toTemplateDependencies(AuditRun $run): array
    {
        $unresolvedComponents = array_values($run->depUnresolvedComponents);
        usort($unresolvedComponents, static fn (array $a, array $b): int => ($a['line'] <=> $b['line']) ?: ($a['reason'] <=> $b['reason']));
        $includesByKey = $this->includesByKey;
        ksort($includesByKey);

        return [
            'functions' => self::sortedKeys($this->functions),
            'filters' => self::sortedKeys($this->filters),
            'components' => self::sortedKeys($run->depComponents),
            'unresolvedComponents' => $unresolvedComponents,
            'hasProps' => $this->hasProps,
            'extends' => self::sortedKeys($this->extends),
            'uses' => self::sortedKeys($this->uses),
            'embeds' => self::sortedKeys($this->embeds),
            'formThemes' => self::sortedKeys($this->formThemes),
            'includes' => array_values($includesByKey),
        ];
    }

    /**
     * @param array<string, true> $map
     * @return list<string>
     */
    private static function sortedKeys(array $map): array
    {
        $keys = array_keys($map);
        sort($keys);

        return $keys;
    }
}
