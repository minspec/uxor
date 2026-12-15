<?php

declare(strict_types=1);

namespace App\Command;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

#[Exclude]
final class StaticImportMap
{
    public static function rewrite(string $json, StaticPreviewUrls $urls, string $path): string
    {
        try {
            $map = json_decode($json, flags: \JSON_THROW_ON_ERROR);
            if (!$map instanceof \stdClass) {
                throw new \JsonException('Expected an object.');
            }
            foreach (['imports', 'scopes', 'integrity'] as $section) {
                if (!property_exists($map, $section)) {
                    continue;
                }
                $map->{$section} = self::mapUrls($map->{$section}, $section, $urls);
            }

            // Script text is raw HTML. Keep literal closing tags escaped when writing JSON back.
            return json_encode($map, \JSON_THROW_ON_ERROR | \JSON_HEX_TAG | \JSON_UNESCAPED_SLASHES | \JSON_PRETTY_PRINT);
        } catch (\JsonException $exception) {
            throw new \RuntimeException(\sprintf('Invalid import map on %s: %s', $path, $exception->getMessage()), previous: $exception);
        }
    }

    /** Import specifiers, scope prefixes and integrity keys can all be local asset URLs. */
    private static function mapUrls(mixed $entries, string $section, StaticPreviewUrls $urls): \stdClass
    {
        if (!$entries instanceof \stdClass) {
            throw new \JsonException(\sprintf('Expected an object for %s.', $section));
        }
        $result = [];
        foreach (get_object_vars($entries) as $key => $value) {
            $result[$urls->asset((string) $key)] = match (true) {
                'scopes' === $section => self::mapUrls($value, 'imports', $urls),
                'imports' === $section && \is_string($value) => $urls->asset($value),
                default => $value,
            };
        }

        return (object) $result;
    }
}
