<?php

declare(strict_types=1);

namespace App\Command;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Rewrites rendered preview HTML for static export: per-theme directories, Live removal, and asset base paths.
 */
#[Exclude]
final class StaticExportRewriter
{
    public static function rewrite(string $html, string $basePath, string $path): string
    {
        $html = self::checked(preg_replace_callback(
            '#(/preview/[a-z0-9-]+/[a-z0-9-]+)\?theme=(light|dark)(?:(?:&amp;|&)([^"\'\s<>]*))?#',
            static fn (array $match): string => $match[1].'/'.$match[2].'/'.(isset($match[3]) && '' !== $match[3] ? '?'.$match[3] : ''),
            $html,
        ), 'rewrite the preview links', $path);

        if (1 === preg_match('#^(/preview/[a-z0-9-]+/[a-z0-9-]+)\?theme=(light|dark)$#', $path, $preview)) {
            $html = str_replace(
                'action="'.$basePath.$preview[1].'"',
                'action="'.$basePath.$preview[1].'/'.$preview[2].'/"',
                $html,
            );
        }

        $html = self::checked(preg_replace_callback(
            '#\bdata-controller="([^"]*)"#',
            static fn (array $match): string => 'data-controller="'.trim(self::checked(preg_replace('#(?:^|\s)live(?=\s|$)#', ' ', $match[1]), "remove Live's controller", $path)).'"',
            $html,
        ), "remove Live's controller", $path);

        return self::checked(preg_replace('#(["\'])/assets/#', '$1'.$basePath.'/assets/', $html), 'prefix the asset URLs', $path);
    }

    private static function checked(?string $result, string $step, string $path): string
    {
        return $result ?? throw new \RuntimeException(\sprintf('The static export could not %s on %s: %s.', $step, $path, preg_last_error_msg()));
    }
}
