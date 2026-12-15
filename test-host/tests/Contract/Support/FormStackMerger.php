<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Merges enclosing `<form>` stacks across control-flow branches.
 *
 * @phpstan-import-type FormContext from TwigAstContractAnalyzer
 */
final class FormStackMerger
{
    /**
     * @param list<FormContext> $entryStack
     * @param list<list<FormContext>> $exitStacks
     * @return list<FormContext>
     */
    public static function merge(array $entryStack, array $exitStacks): array
    {
        if ([] === $exitStacks || array_all($exitStacks, static fn (array $stack): bool => $stack === $entryStack)) {
            return $entryStack;
        }
        $maxDepth = 0;
        foreach ($exitStacks as $stack) {
            $maxDepth = max($maxDepth, \count($stack));
        }

        /** @var list<FormContext> $merged */
        $merged = [];
        for ($d = 0; $d < $maxDepth; ++$d) {
            $frame = FormFrameMerger::mergeAtDepth($exitStacks, $d);
            if (null !== $frame) {
                $merged[] = $frame;
            }
        }

        return $merged;
    }
}
