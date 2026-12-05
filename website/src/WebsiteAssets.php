<?php

declare(strict_types=1);

namespace UXor\Website;

use Symfony\Component\Filesystem\Filesystem;

/**
 * Minifies and content-hashes static website assets at build time without Node.js or external tools.
 *
 * Stable social-preview assets (`og-image.jpg`) keep predictable URLs for social crawlers; page assets
 * (`site.css`, `site.js`, `hero.webp`, `logo.jpg`) receive 8-character SHA-256 content hashes for cache busting.
 */
final class WebsiteAssets
{
    /** Assets kept at stable unhashed filenames (for external crawlers caching social preview URLs). */
    private const STABLE_FILES = ['og-image.jpg'];

    /**
     * Publishes optimized assets from $sourceDir into $targetDir and returns a map of logical filename -> emitted filename.
     *
     * @return array<string, string>
     */
    public static function publish(string $sourceDir, string $targetDir): array
    {
        $files = new Filesystem();
        $files->mkdir($targetDir);

        $map = [];
        $entries = scandir($sourceDir);
        if (false === $entries) {
            throw new \RuntimeException('Unable to read website assets directory: '.$sourceDir);
        }

        // First publish non-CSS assets so CSS `url("./...")` references can be rewritten to hashed filenames.
        $cssFiles = [];
        foreach ($entries as $name) {
            if ('.' === $name || '..' === $name || str_starts_with($name, '.')) {
                continue;
            }
            $path = $sourceDir.'/'.$name;
            if (!is_file($path)) {
                continue;
            }
            if (str_ends_with($name, '.css')) {
                $cssFiles[] = $name;
                continue;
            }
            $content = $files->readFile($path);
            if (str_ends_with($name, '.js')) {
                $content = self::minifyJs($content);
            }
            $emitted = in_array($name, self::STABLE_FILES, true) ? $name : self::hashedName($name, $content);
            $files->dumpFile($targetDir.'/'.$emitted, $content);
            $map[$name] = $emitted;
        }

        foreach ($cssFiles as $name) {
            $content = $files->readFile($sourceDir.'/'.$name);
            foreach ($map as $logical => $emitted) {
                $content = str_replace('url("./'.$logical.'")', 'url("./'.$emitted.'")', $content);
            }
            $minified = self::minifyCss($content);
            $emitted = self::hashedName($name, $minified);
            $files->dumpFile($targetDir.'/'.$emitted, $minified);
            $map[$name] = $emitted;
        }

        return $map;
    }

    public static function minifyCss(string $css): string
    {
        $length = strlen($css);
        $out = '';
        $inString = null;
        $parenDepth = 0;

        for ($i = 0; $i < $length; ++$i) {
            $ch = $css[$i];
            $next = $i + 1 < $length ? $css[$i + 1] : '';

            if (null !== $inString) {
                $out .= $ch;
                if ('\\' === $ch && $i + 1 < $length) {
                    $out .= $css[++$i];
                } elseif ($ch === $inString) {
                    $inString = null;
                }
                continue;
            }

            // Strip /* ... */ comments.
            if ('/' === $ch && '*' === $next) {
                $end = strpos($css, '*/', $i + 2);
                if (false === $end) {
                    break;
                }
                $i = $end + 1;
                continue;
            }

            if ('"' === $ch || "'" === $ch) {
                $inString = $ch;
                $out .= $ch;
                continue;
            }

            if ('(' === $ch) {
                ++$parenDepth;
                $out .= $ch;
                continue;
            }
            if (')' === $ch) {
                $parenDepth = max(0, $parenDepth - 1);
                $out .= $ch;
                continue;
            }

            if (ctype_space($ch)) {
                // Collapse any whitespace run into a single space, then drop it around structural punctuation outside ().
                while ($i + 1 < $length && ctype_space($css[$i + 1])) {
                    ++$i;
                }
                $prev = '' !== $out ? $out[strlen($out) - 1] : '';
                $peek = $i + 1 < $length ? $css[$i + 1] : '';
                if (0 === $parenDepth && ('' === $prev || '' === $peek || str_contains('{};,>~', $prev) || str_contains('{};,>~', $peek))) {
                    continue;
                }
                if (':' === $prev && 0 === $parenDepth) {
                    continue;
                }
                if (',' === $prev || '(' === $prev || ')' === $peek) {
                    continue;
                }
                $out .= ' ';
                continue;
            }

            // Drop trailing semicolon right before closing brace.
            if (';' === $ch) {
                $j = $i + 1;
                while ($j < $length && ctype_space($css[$j])) {
                    ++$j;
                }
                if ($j < $length && '}' === $css[$j]) {
                    continue;
                }
            }

            $out .= $ch;
        }

        return trim($out)."\n";
    }

    public static function minifyJs(string $js): string
    {
        $length = strlen($js);
        $stripped = '';
        $inString = null;

        for ($i = 0; $i < $length; ++$i) {
            $ch = $js[$i];
            $next = $i + 1 < $length ? $js[$i + 1] : '';

            if (null !== $inString) {
                $stripped .= $ch;
                if ('\\' === $ch && $i + 1 < $length) {
                    $stripped .= $js[++$i];
                } elseif ($ch === $inString) {
                    $inString = null;
                }
                continue;
            }

            if ('"' === $ch || "'" === $ch || '`' === $ch) {
                $inString = $ch;
                $stripped .= $ch;
                continue;
            }

            if ('/' === $ch && '/' === $next) {
                $end = strpos($js, "\n", $i + 2);
                if (false === $end) {
                    break;
                }
                $stripped .= "\n";
                $i = $end;
                continue;
            }

            if ('/' === $ch && '*' === $next) {
                $end = strpos($js, '*/', $i + 2);
                if (false === $end) {
                    break;
                }
                $i = $end + 1;
                continue;
            }

            $stripped .= $ch;
        }

        $lines = [];
        foreach (explode("\n", $stripped) as $line) {
            $trimmed = trim($line);
            if ('' !== $trimmed) {
                $lines[] = $trimmed;
            }
        }

        return implode("\n", $lines)."\n";
    }

    private static function hashedName(string $name, string $content): string
    {
        $hash = substr(hash('sha256', $content), 0, 8);
        $dot = strrpos($name, '.');
        if (false === $dot) {
            return $name.'.'.$hash;
        }

        return substr($name, 0, $dot).'.'.$hash.substr($name, $dot);
    }
}
