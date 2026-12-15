<?php

declare(strict_types=1);

namespace App\Command;

use Dom\HTMLDocument;
use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Adapt a rendered preview to the theme directories and assets served by the static site. */
#[Exclude]
final class StaticExportRewriter
{
    public static function rewrite(string $html, string $basePath, string $path): string
    {
        $document = HTMLDocument::createFromString($html, \LIBXML_NOERROR, 'UTF-8');
        $urls = new StaticPreviewUrls($basePath);
        $current = $basePath.explode('?', $path, limit: 2)[0];

        foreach ($document->getElementsByTagName('*') as $element) {
            // Live has no server on the static site. Keep the other controllers on the same element.
            if ($element->matches('[data-controller~="live"]')) {
                $controllers = (string) $element->getAttribute('data-controller');
                $tokens = explode(' ', strtr($controllers, from: "\t\n\f\r", to: '    '));
                $element->setAttribute('data-controller', implode(' ', array_diff($tokens, ['live', ''])));
            }

            // Search forms send the theme as a field, but need to submit to the saved page.
            if ('form' === $element->localName && $current === $element->getAttribute('action')) {
                $element->setAttribute('action', $urls->preview($basePath.$path));
            }
            if ($element->matches('a[href], area[href]')) {
                $element->setAttribute('href', $urls->preview((string) $element->getAttribute('href')));
            }

            foreach (['href', 'src', 'poster'] as $attribute) {
                $value = $element->getAttribute($attribute);
                if (null !== $value && str_starts_with($value, '/assets/')) {
                    $element->setAttribute($attribute, $urls->asset($value));
                }
            }
            if ($element->matches('script[type="importmap" i]')) {
                $element->textContent = StaticImportMap::rewrite($element->textContent ?? '', $urls, $path);
            }
        }

        return $document->saveHtml();
    }
}
