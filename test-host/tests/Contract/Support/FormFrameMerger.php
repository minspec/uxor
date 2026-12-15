<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Conservatively merges FormContext frames at a single nesting depth across control-flow exit stacks.
 *
 * @phpstan-import-type FormActionVariant from TwigAstContractAnalyzer
 * @phpstan-import-type FormContext from TwigAstContractAnalyzer
 */
final class FormFrameMerger
{
    /**
     * @param list<list<FormContext>> $exitStacks
     * @return FormContext|null
     */
    public static function mergeAtDepth(array $exitStacks, int $depth): ?array
    {
        $line = null;
        $isPostCapable = false;
        $allUnconditionallyOpen = true;
        /** @var list<FormActionVariant> $actionVariants */
        $actionVariants = [];
        /** @var list<FormActionVariant> $postActionVariants */
        $postActionVariants = [];
        $allHadActionProblems = true;
        $commonId = null;
        $idConsistent = true;
        $presentInAll = true;

        foreach ($exitStacks as $stack) {
            if (!isset($stack[$depth])) {
                $presentInAll = false;
                $idConsistent = false;
                $allUnconditionallyOpen = false;
                $allHadActionProblems = false;
                continue;
            }
            $ctx = $stack[$depth];
            if (null === $line) {
                $line = $ctx['line'];
                $commonId = $ctx['id'];
            } elseif ($commonId !== $ctx['id']) {
                $idConsistent = false;
            }
            $isPostCapable = $isPostCapable || $ctx['isPostCapable'];
            $allUnconditionallyOpen = $allUnconditionallyOpen && $ctx['unconditionallyOpen'];
            $allHadActionProblems = $allHadActionProblems && $ctx['hasActionProblems'];
            array_push($actionVariants, ...$ctx['actionVariants']);
            array_push($postActionVariants, ...$ctx['postActionVariants']);
        }

        if (null === $line) {
            return null;
        }

        return [
            'line' => $line,
            'isPostCapable' => $isPostCapable,
            'unconditionallyOpen' => $presentInAll && $allUnconditionallyOpen,
            'id' => ($presentInAll && $idConsistent) ? $commonId : null,
            'actionVariants' => $actionVariants,
            'postActionVariants' => $postActionVariants,
            'hasActionProblems' => $presentInAll && $allHadActionProblems,
        ];
    }
}
