<?php

namespace UXor\Website;

/**
 * What the website does to documentation written for the repository (recipe READMEs and guides) before
 * it shows it (RecipeDocs, GuideDocs): its relative links name files in the repository, which the website serves under
 * other URLs, and its code blocks and tables can scroll sideways.
 */
final class DocMarkup
{
    /**
     * A code block and a table scroll sideways when they are wider than the page: each can take the focus, so a
     * keyboard reaches what is past its edge (axe: scrollable-region-focusable). CommonMark writes them bare.
     */
    public static function focusableScrolling(string $html): string
    {
        $html = str_replace('<pre>', '<pre tabindex="0">', $html);

        return str_replace(['<table>', '</table>'], ['<div class="recipe-doc-table" tabindex="0"><table>', '</table></div>'], $html);
    }

    /**
     * Each relative link of rendered HTML (`<a href="../spinner/README.md#usage">`), resolved from the repository's
     * root by $url. A supplied repository link prefix also identifies paths from the repository root; when $pinnedUrl
     * is provided, links matching $repositoryPrefix use it and remain unchanged whenever it returns null.
     *
     * @param string                     $dir       the directory of the documentation's file in the repository ('' for its root)
     * @param \Closure(string): string   $url       the URL of a file, given its path from the repository's root
     * @param ?\Closure(string): ?string $pinnedUrl optional resolver for links already pointing to $repositoryPrefix
     */
    public static function resolveHtmlLinks(
        string $html,
        string $dir,
        \Closure $url,
        ?string $repositoryPrefix = null,
        ?\Closure $pinnedUrl = null,
    ): string {
        return preg_replace_callback(
            '#<a href="([^"\#]+)(\#[^"]*)?"#i',
            static function (array $match) use ($dir, $url, $repositoryPrefix, $pinnedUrl): string {
                $resolved = self::linkPath(html_entity_decode($match[1]), $dir, $repositoryPrefix);
                if (null === $resolved) {
                    return $match[0];
                }
                [$path, $fromPrefix] = $resolved;
                $target = ($fromPrefix && null !== $pinnedUrl) ? $pinnedUrl($path) : $url($path);

                return null === $target ? $match[0] : \sprintf('<a href="%s%s"', htmlspecialchars($target, \ENT_QUOTES), $match[2] ?? '');
            },
            $html,
        ) ?? $html;
    }

    /**
     * The same in Markdown (`](../spinner/README.md#usage)`), outside its code blocks: a link there is an example's.
     *
     * @param \Closure(string): string   $url
     * @param ?\Closure(string): ?string $pinnedUrl
     */
    public static function resolveMarkdownLinks(
        string $markdown,
        string $dir,
        \Closure $url,
        ?string $repositoryPrefix = null,
        ?\Closure $pinnedUrl = null,
    ): string {
        $fence = null;
        $lines = [];
        foreach (explode("\n", $markdown) as $line) {
            if (preg_match('/^\h*(`{3,}|~{3,})/', $line, $marker)) {
                if (null === $fence) {
                    $fence = $marker[1];
                } elseif (str_starts_with(ltrim($line), $fence)) {
                    $fence = null;
                }
            } elseif (null === $fence) {
                $line = preg_replace_callback(
                    '/\]\(([^)\s#]+)(#[^)\s]*)?\)/',
                    static function (array $match) use ($dir, $url, $repositoryPrefix, $pinnedUrl): string {
                        $resolved = self::linkPath($match[1], $dir, $repositoryPrefix);
                        if (null === $resolved) {
                            return $match[0];
                        }
                        [$path, $fromPrefix] = $resolved;
                        $target = ($fromPrefix && null !== $pinnedUrl) ? $pinnedUrl($path) : $url($path);

                        return null === $target ? $match[0] : ']('.$target.($match[2] ?? '').')';
                    },
                    $line,
                ) ?? $line;
            }
            $lines[] = $line;
        }

        return implode("\n", $lines);
    }

    /** @return array{0: string, 1: bool}|null [repositoryPath, fromRepositoryPrefix] */
    private static function linkPath(string $target, string $dir, ?string $repositoryPrefix): ?array
    {
        $fromPrefix = false;
        if (null !== $repositoryPrefix && str_starts_with($target, $repositoryPrefix)) {
            $rest = substr($target, \strlen($repositoryPrefix));
            if (str_ends_with($repositoryPrefix, '/blob/')) {
                if (!preg_match('#^(?:main|\d+\.\d+\.\d+|[0-9a-f]{40})/(.+)$#', $rest, $match)) {
                    return null;
                }
                $rest = $match[1];
            }
            $dir = '';
            $target = $rest;
            $fromPrefix = true;
        } elseif (preg_match('#^(?:[a-z][a-z0-9+.-]*:|/)#i', $target)) {
            return null;
        }

        return [self::repositoryPath($dir, $target), $fromPrefix];
    }

    /**
     * A path a file in $dir gives, relative to it, from the repository's root.
     */
    public static function repositoryPath(string $dir, string $relative): string
    {
        $parts = [];
        foreach (explode('/', $dir.'/'.$relative) as $part) {
            if ('..' === $part) {
                array_pop($parts);
            } elseif ('' !== $part && '.' !== $part) {
                $parts[] = $part;
            }
        }

        return implode('/', $parts);
    }
}
