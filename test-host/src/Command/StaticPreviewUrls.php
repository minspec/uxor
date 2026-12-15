<?php

declare(strict_types=1);

namespace App\Command;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

#[Exclude]
final readonly class StaticPreviewUrls
{
    public function __construct(private string $basePath)
    {
    }

    public function asset(string $url): string
    {
        // The site itself may be mounted under /assets/.
        if (str_starts_with($url, $this->basePath.'/assets/') || str_starts_with($url, $this->basePath.'/preview/')) {
            return $url;
        }

        return str_starts_with($url, '/assets/') ? $this->basePath.$url : $url;
    }

    public function preview(string $url): string
    {
        $prefix = $this->basePath.'/preview/';
        if (!str_starts_with($url, $prefix)) {
            return $url;
        }
        $parts = parse_url($url);
        $route = $parts['path'] ?? '';
        $segments = explode('/', substr($route, \strlen($prefix)));
        if (2 !== \count($segments) || \in_array('', $segments, strict: true)) {
            return $url;
        }

        // Keep repeated query keys, ordering and percent encoding when removing the theme.
        $query = explode('&', $parts['query'] ?? '');
        foreach ($query as $index => $parameter) {
            if ('theme=light' !== $parameter && 'theme=dark' !== $parameter) {
                continue;
            }
            unset($query[$index]);
            $suffix = implode('&', $query);

            return $route.'/'.substr($parameter, \strlen('theme=')).'/'
                .('' === $suffix ? '' : '?'.$suffix)
                .(null !== ($parts['fragment'] ?? null) ? '#'.$parts['fragment'] : '');
        }

        return $url;
    }
}
