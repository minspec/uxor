<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Node;

/**
 * Checks whether a `|uxor_safe_url(...)` call specifies the required `('same_origin', null)` arguments.
 */
final class SafeUrlArgumentsChecker
{
    public static function hasSameOriginNullArguments(Node $arguments): bool
    {
        $positional = [];
        $named = [];
        foreach ($arguments as $key => $arg) {
            if (\is_string($key)) {
                $named[$key] = $arg;
            } else {
                $positional[] = $arg;
            }
        }
        $policy = $named['policy'] ?? ($positional[0] ?? null);
        $fallback = $named['fallback'] ?? ($positional[1] ?? null);

        return $policy instanceof ConstantExpression
            && 'same_origin' === $policy->getAttribute('value')
            && $fallback instanceof ConstantExpression
            && null === $fallback->getAttribute('value');
    }
}
