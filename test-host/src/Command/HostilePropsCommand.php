<?php

namespace App\Command;

use App\Kit\PreviewForms;
use Symfony\Component\Console\Attribute\AsCommand;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Output\OutputInterface;
use Twig\Environment;
use UXor\Kit\KitReader;

/**
 * Renders the components whose props shape the markup with hostile and ordinary values, as JSON, for
 * tests/e2e/hostile-props.spec.ts: the `as` tag of six components, the attribute names of FormField's
 * `labelAttr` and `helpAttr`, every guarded link and image prop, every component given inline event handlers
 * (`on…`) among its attributes, and the Calendar's dates, modifier names and hidden-input attributes. Every value
 * is a constant of HostilePropsCatalog, never request data; the spec loads each rendering in the browser and
 * checks what it parsed.
 */
#[AsCommand('app:hostile-props', description: 'Renders the components with hostile prop values, as JSON')]
final class HostilePropsCommand
{
    public function __construct(
        private readonly Environment $twig,
        private readonly PreviewForms $forms,
        private readonly KitReader $kit,
    ) {
    }

    public function __invoke(OutputInterface $output): int
    {
        $renderer = new HostilePropsTemplateRenderer($this->twig, $this->forms, $this->kit);
        $cases = new HostilePropsCaseBuilder($renderer);
        $actions = new HostilePropsActionCaseBuilder($renderer);
        $components = new HostilePropsComponentBuilder($renderer);

        $output->writeln(json_encode([
            'tags' => $cases->tags(),
            'attributes' => $components->attributes(),
            'urls' => $cases->urls(),
            'actions' => $actions->actions(),
            'missingActionComponents' => $components->missingActionComponents(),
            'images' => $actions->images(),
            'handlers' => $components->handlers(),
            'calendar' => $components->calendar(),
            'editor' => $components->editor(),
            'markdown' => $components->markdown(),
            'chart' => $components->chart(),
            'sidebar' => $components->sidebar(),
        ], \JSON_THROW_ON_ERROR | \JSON_UNESCAPED_SLASHES | \JSON_UNESCAPED_UNICODE));

        return Command::SUCCESS;
    }
}
