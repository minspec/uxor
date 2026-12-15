<?php

declare(strict_types=1);

namespace App\Command;

use Symfony\Component\DependencyInjection\Attribute\Exclude;
use Twig\Markup;

/**
 * Renders POST action and image prop test cases for HostilePropsCommand.
 */
#[Exclude]
final class HostilePropsActionCaseBuilder
{
    public function __construct(
        private readonly HostilePropsTemplateRenderer $renderer,
    ) {
    }

    /** @return list<array{component: string, prop: string, input: string, text: string, allowed: bool, html: string}> */
    public function actions(): array
    {
        $pairs = [
            ...array_map(static fn (mixed $value): array => [$value, false], self::rejectedActions()),
            ...array_map(static fn (mixed $value): array => [$value, true], self::allowedActions()),
        ];

        $cases = [];
        foreach (HostilePropsCatalog::ACTION_PROPS as [$component, $prop, $markup]) {
            foreach ($pairs as [$value, $allowed]) {
                $cases[] = [
                    'component' => $component,
                    'prop' => $prop,
                    'input' => HostilePropsCatalog::describe($value),
                    'text' => (string) $value,
                    'allowed' => $allowed,
                    'html' => $this->renderer->render($markup, ['value' => $value]),
                ];
            }
        }

        return $cases;
    }

    /** @return list<array{component: string, prop: string, input: string, text: string, html: string}> */
    public function images(): array
    {
        $values = [...HostilePropsCatalog::hostileUrls(), ...HostilePropsCatalog::ordinaryUrls()];
        $cases = [];
        foreach (HostilePropsCatalog::IMAGE_PROPS as [$component, $prop, $markup]) {
            foreach ($values as $value) {
                $cases[] = [
                    'component' => $component,
                    'prop' => $prop,
                    'input' => HostilePropsCatalog::describe($value),
                    'text' => (string) $value,
                    'html' => $this->renderer->render($markup, ['value' => $value]),
                ];
            }
        }

        return $cases;
    }

    /** @return list<mixed> */
    private static function rejectedActions(): array
    {
        return [
            ...HostilePropsCatalog::hostileActionSchemes(),
            '',
            '   ',
            "\t\n ",
            'mailto:team@example.com',
            'tel:+15550100',
            'blob:https://app.example/1',
            'https://evil.example/actions/delete',
            'http://evil.example/do',
            'http://app.example/actions/delete',
            'https://app.example:8443/actions/delete',
            'https://app.example/actions/delete',
            'HTTP://APP.EXAMPLE/actions/delete',
            '//evil.example/actions/delete',
            '//app.example/actions/delete',
            '///evil.example/actions/delete',
            '  //evil.example/actions/delete',
            "\x01//evil.example/actions/delete",
            "/\t/evil.example/actions/delete",
            "/\n/evil.example/actions/delete",
            '\\\\evil.example/actions/delete',
            '/\\evil.example/actions/delete',
            '\\/evil.example/actions/delete',
            '\\evil.example/actions/delete',
            "/\r\\evil.example/actions/delete",
        ];
    }

    /** @return list<mixed> */
    private static function allowedActions(): array
    {
        return [
            '/',
            '/actions/delete',
            '/actions/delete?next=https://evil.example#top',
            '#',
            '?step=2',
            './delete',
            '../delete',
            '" onmouseover="window.__xss=1',
            new Markup('/actions/delete?q="><script>window.__xss=1</script>', 'UTF-8'),
        ];
    }
}
