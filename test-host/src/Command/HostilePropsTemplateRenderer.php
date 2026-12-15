<?php

declare(strict_types=1);

namespace App\Command;

use App\Kit\PreviewForms;
use Symfony\Component\DependencyInjection\Attribute\Exclude;
use Twig\Environment;
use Twig\TemplateWrapper;
use UXor\Kit\KitReader;

/**
 * Compiles and renders cached Twig templates and discovers component templates for HostilePropsCommand.
 */
#[Exclude]
final class HostilePropsTemplateRenderer
{
    /** @var array<string, TemplateWrapper> */
    private array $templates = [];

    public function __construct(
        private readonly Environment $twig,
        private readonly PreviewForms $forms,
        private readonly KitReader $kit,
    ) {
    }

    /** @param array<string, mixed> $context */
    public function render(string $markup, array $context): string
    {
        return ($this->templates[$markup] ??= $this->twig->createTemplate($markup))->render($context);
    }

    /** @return array<string, mixed> */
    public function contextFor(?string $recipe): array
    {
        return null === $recipe ? [] : $this->forms->contextFor($recipe);
    }

    /**
     * Component templates from the kit's recipes, keyed by component name (e.g. `Button`, `Accordion:Item`).
     *
     * @return array<string, string>
     */
    public function componentTemplates(): array
    {
        $templates = [];
        foreach ($this->kit->getRecipes() as $recipe) {
            foreach ($recipe->getFiles() as $file) {
                $dest = str_replace('\\', '/', $file->destinationRelativePathName);
                if (!str_starts_with($dest, 'templates/components/') || !str_ends_with($dest, '.html.twig')) {
                    continue;
                }
                $component = str_replace('/', ':', substr($dest, \strlen('templates/components/'), -\strlen('.html.twig')));
                $templates[$component] = (string) file_get_contents($recipe->absolutePath.'/'.$file->sourceRelativePathName);
            }
        }
        ksort($templates);

        return $templates;
    }
}
