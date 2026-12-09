<?php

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
     * @param ComponentAttributes|array<int|string, mixed> $attributes
     * @param list<string>                                 $exclude    Exact lowercase attribute names or `prefix*` patterns to drop.
     *
     * @return ($attributes is ComponentAttributes ? ComponentAttributes : array<string, mixed>)
     */
    public static function safeAttributes(ComponentAttributes|array $attributes, array $exclude = []): ComponentAttributes|array
    {
        $isComponentAttributes = $attributes instanceof ComponentAttributes;
        $all = $isComponentAttributes ? $attributes->all() : $attributes;
        if ([] === $all) {
            return $isComponentAttributes ? $attributes : [];
        }

        $exactExcludes = [];
        $prefixExcludes = [];
        foreach ($exclude as $pattern) {
            $normalized = strtolower(trim($pattern));
            if ('' === $normalized) {
                continue;
            }
            if (str_ends_with($normalized, '*')) {
                $prefixExcludes[] = substr($normalized, 0, -1);
            } else {
                $exactExcludes[$normalized] = true;
            }
        }

        $sanitized = [];
        foreach ($all as $name => $value) {
            $key = (string) $name;
            $normalized = strtolower(ltrim($key, "\x00..\x20"));

            if (
                str_starts_with($normalized, 'on')
                || 'srcset' === $normalized
                || 'ping' === $normalized
                || isset($exactExcludes[$normalized])
                || self::matchesPrefix($normalized, $prefixExcludes)
            ) {
                continue;
            }

            if (('href' === $normalized || 'formaction' === $normalized) && null !== $value && !\is_bool($value)) {
                $value = self::safeUrl($value, 'link', '#');
            } elseif ('src' === $normalized && null !== $value && !\is_bool($value)) {
                $value = self::safeUrl($value, 'http', null);
            }

            $sanitized[$key] = $value;
        }

        return $isComponentAttributes
            ? $attributes->without(...array_map('strval', array_keys($all)))->defaults($sanitized)
            : $sanitized;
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
            default => throw new \InvalidArgumentException(\sprintf('Unknown UXor URL policy "%s". Expected "link", "http", or "same_origin".', $policy)),
        };

        $raw = \is_scalar($value) || $value instanceof \Stringable ? (string) $value : '';
        $normalized = trim(str_replace(["\t", "\n", "\r"], '', $raw), "\x00..\x20");

        if ('' === $normalized) {
            return $fallback;
        }

        return 1 === preg_match($pattern, $normalized) ? $raw : $fallback;
    }

    /**
     * @param list<string> $prefixes
     */
    private static function matchesPrefix(string $name, array $prefixes): bool
    {
        foreach ($prefixes as $prefix) {
            if ('' !== $prefix && str_starts_with($name, $prefix)) {
                return true;
            }
        }

        return false;
    }
}
