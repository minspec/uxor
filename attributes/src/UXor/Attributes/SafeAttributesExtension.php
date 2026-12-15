<?php

declare(strict_types=1);

namespace App\UXor\Attributes;

use Symfony\UX\TwigComponent\ComponentAttributes;
use Twig\Extension\AbstractExtension;
use Twig\TwigFilter;

/**
 * Shared HTML attribute and URL policy for UXor Twig components.
 *
 * - `attributes|uxor_safe_attributes(exclude = [])`: drops any attribute whose normalized name starts with `on`
 *   (inline event handlers), equals `srcset` or `ping`, or matches `exclude` (exact name or `prefix*`), and runs
 *   string `href`/`formaction` values through the `link` URL policy and `src` values through the `http` URL policy.
 * - `value|uxor_safe_url(policy = 'link', fallback = '#')`: keeps relative URLs and allowed schemes (`http`, `https`,
 *   `mailto`, `tel` for `link`; `http`, `https` for `http`), or same-origin relative URLs only (`same_origin`,
 *   rejecting schemes, scheme-relative `//…`, and leading/second-character backslashes), normalizing ASCII
 *   tabs/newlines and leading C0 controls the way browsers parse URLs; returns `fallback` when rejected, or `null`
 *   for a `null` input.
 */
final class SafeAttributesExtension extends AbstractExtension
{
    private const LINK_PATTERN = '/^(?:(?:https?|mailto|tel):|(?![a-z][a-z0-9+.-]*:))/i';
    private const HTTP_PATTERN = '/^(?:https?:|(?![a-z][a-z0-9+.-]*:))/i';
    private const SAME_ORIGIN_PATTERN = '/^(?![a-z][a-z0-9+.-]*:)(?!\\\\)(?!\/[\/\\\\])/i';

    public function getFilters(): array
    {
        return [
            new TwigFilter('uxor_safe_attributes', self::safeAttributes(...)),
            new TwigFilter('uxor_safe_url', self::safeUrl(...)),
        ];
    }

    /**
     * @template TKey of array-key
     *
     * @param ComponentAttributes|array<TKey, mixed> $attributes
     * @param list<array-key> $exclude Exact attribute keys or `prefix*` patterns to drop.
     *
     * @return ($attributes is ComponentAttributes ? ComponentAttributes : array<TKey, mixed>)
     */
    public static function safeAttributes(
        ComponentAttributes|array $attributes,
        array $exclude = [],
    ): ComponentAttributes|array {
        if (\is_array($attributes)) {
            return self::filterAttributes($attributes, $exclude);
        }

        $all = $attributes->all();
        return [] === $all
            ? $attributes
            : $attributes
                ->without(...array_map('strval', array_keys($all)))
                ->defaults(self::filterAttributes($all, $exclude));
    }

    /**
     * @template TKey of array-key
     *
     * @param array<TKey, mixed> $all
     * @param list<array-key> $exclude
     *
     * @return array<TKey, mixed>
     */
    private static function filterAttributes(array $all, array $exclude): array
    {
        $exact = ['srcset' => true, 'ping' => true];
        $prefixes = ['on'];
        foreach ($exclude as $pattern) {
            $pattern = strtolower(trim((string) $pattern));
            if (\in_array($pattern, ['', '*'], strict: true)) {
                continue;
            }

            if (str_ends_with($pattern, '*')) {
                $prefixes[] = substr($pattern, offset: 0, length: -1);
                continue;
            }

            $exact[$pattern] = true;
        }

        $sanitized = [];
        foreach (array_keys($all) as $name) {
            $normalized = strtolower(ltrim((string) $name, characters: "\x00..\x20"));

            if (
                array_key_exists($normalized, $exact)
                || array_any($prefixes, static fn(string $prefix): bool => str_starts_with($normalized, $prefix))
            ) {
                continue;
            }

            $sanitized[$name] = self::attributeValue($normalized, $all[$name]);
        }

        return $sanitized;
    }

    private static function attributeValue(string $name, mixed $value): mixed
    {
        if (\is_bool($value)) {
            return $value;
        }

        return match ($name) {
            'href', 'formaction' => self::safeUrl($value),
            'src' => self::safeUrl($value, 'http', null),
            default => $value,
        };
    }

    public static function safeUrl(mixed $value, string $policy = 'link', ?string $fallback = '#'): ?string
    {
        if (null === $value) {
            return null;
        }

        $pattern = match ($policy) {
            'link' => self::LINK_PATTERN,
            'http' => self::HTTP_PATTERN,
            'same_origin' => self::SAME_ORIGIN_PATTERN,
            default => throw new \InvalidArgumentException(\sprintf(
                'Unknown UXor URL policy "%s". Expected "link", "http", or "same_origin".',
                $policy,
            )),
        };

        $raw = \is_scalar($value) || $value instanceof \Stringable ? (string) $value : '';
        $normalized = trim(str_replace(["\t", "\n", "\r"], replace: '', subject: $raw), characters: "\x00..\x20");

        if ('' === $normalized) {
            return $fallback;
        }

        return 1 === preg_match($pattern, $normalized) ? $raw : $fallback;
    }
}
