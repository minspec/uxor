<?php

declare(strict_types=1);

namespace App\Command;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Renders `as`-tag and link URL prop test cases for HostilePropsCommand.
 */
#[Exclude]
final class HostilePropsCaseBuilder
{
    public function __construct(
        private readonly HostilePropsTemplateRenderer $renderer,
    ) {
    }

    /** @return list<array{component: string, input: string, expected: string, html: string}> */
    public function tags(): array
    {
        $cases = [];
        foreach (HostilePropsCatalog::TAG_COMPONENTS as $component => [$default, $allowed, $markup]) {
            $values = array_map(static fn (mixed $value): array => [$value, $default], HostilePropsCatalog::hostileTags());
            foreach ($allowed as $tag) {
                $values[] = [$tag, $tag];
                $values[] = [strtoupper($tag), $tag];
            }
            $values[] = [HostilePropsCatalog::stringable($allowed[1]), $allowed[1]];

            foreach ($values as [$value, $expected]) {
                $cases[] = [
                    'component' => $component,
                    'input' => HostilePropsCatalog::describe($value),
                    'expected' => $expected,
                    'html' => $this->renderer->render(\sprintf($markup, ':as="value"'), ['value' => $value]),
                ];
            }
            foreach (['img src=x onerror=alert(document.domain)', 'script'] as $value) {
                $cases[] = [
                    'component' => $component,
                    'input' => 'spread '.HostilePropsCatalog::describe($value),
                    'expected' => $default,
                    'html' => $this->renderer->render(\sprintf($markup, '{{ ...{as: value} }}'), ['value' => $value]),
                ];
            }
        }

        return $cases;
    }

    /** @return list<array{component: string, prop: string, link: string, input: string, text: string, hostile: bool, html: string}> */
    public function urls(): array
    {
        $values = array_merge(
            array_map(static fn (mixed $value): array => [$value, true], HostilePropsCatalog::hostileUrls()),
            array_map(static fn (mixed $value): array => [$value, false], HostilePropsCatalog::ordinaryUrls()),
        );

        $cases = [];
        foreach (HostilePropsCatalog::URL_PROPS as [$component, $prop, $markup, $link, $formRecipe]) {
            foreach ($values as [$value, $hostile]) {
                $cases[] = [
                    'component' => $component,
                    'prop' => $prop,
                    'link' => $link,
                    'input' => HostilePropsCatalog::describe($value),
                    'text' => (string) $value,
                    'hostile' => $hostile || (\in_array($component, ['OAuthProviderButton', 'SocialLogin'], true) && preg_match('/^(?:mailto|tel):/i', (string) $value)),
                    'html' => $this->renderer->render($markup, ['value' => $value] + $this->renderer->contextFor($formRecipe)),
                ];
            }
        }

        return $cases;
    }
}
