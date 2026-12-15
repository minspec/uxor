<?php

declare(strict_types=1);

namespace App\Tests\Contract;

use App\Tests\Contract\Support\ContractAnalyzerTestCase;
use App\Tests\Contract\Support\ManifestAuditContext;
use App\Tests\Contract\Support\ManifestDeclaration;
use App\Tests\Contract\Support\ManifestRecipeOwners;
use App\Tests\Contract\Support\RecipeManifestLoader;
use App\Tests\Contract\Support\RecipeTemplateDiscovery;
use Symfony\UX\Toolkit\Component\PropsDeclarationParser;

/**
 * Verifies every recipe manifest declares the direct Composer packages and recipe dependencies
 * required by its parsed Twig ASTs.
 */
final class TwigAstManifestDependencyContractTest extends ContractAnalyzerTestCase
{
    /** @var list<string> */
    private const array OPTIONAL_FORM_THEME_WIDGET_HOOKS = [
        'form/uxor_date_picker_widget.html.twig',
        'form/uxor_dropzone_widget.html.twig',
        'form/uxor_editor_widget.html.twig',
        'form/uxor_markdown_widget.html.twig',
    ];

    public function testEveryRecipeManifestDeclaresTwigAstDependenciesAndValidProps(): void
    {
        $analyzer = $this->analyzer();
        $propsParser = new PropsDeclarationParser();
        $templates = $this->recipeTemplates();
        $declaredDeps = RecipeManifestLoader::loadDeclaredDependencies($this->repoRoot());
        $ownership = RecipeManifestLoader::buildOwnershipMaps($templates);

        $auditedTemplates = 0;
        $problems = [];
        foreach ($templates as $relPath => $source) {
            $slash = strpos($relPath, '/');
            self::assertNotFalse($slash);
            $recipeName = substr($relPath, 0, $slash);
            $ast = $analyzer->parse($source, $relPath);
            $audit = $analyzer->auditManifestDependencies(
                $ast,
                new ManifestAuditContext(
                    $relPath,
                    new ManifestDeclaration($recipeName, $declaredDeps[$recipeName]['composer'], $declaredDeps[$recipeName]['recipe']),
                    new ManifestRecipeOwners(
                        $ownership['componentOwners'],
                        $ownership['templateOwners'],
                        'form-theme' === $recipeName ? self::OPTIONAL_FORM_THEME_WIDGET_HOOKS : [],
                    ),
                ),
            );
            ++$auditedTemplates;
            array_push($problems, ...$audit['problems']);
            if ([] !== $analyzer->findPropsNodes($ast) && null === $propsParser->parse($source)) {
                $problems[] = \sprintf('%s: Twig AST contains PropsNode but PropsDeclarationParser failed to parse it', $relPath);
            }
        }

        self::assertGreaterThanOrEqual(160, $auditedTemplates, 'Expected to audit manifest dependencies across all recipe templates.');
        self::assertSame([], $problems, implode("\n", $problems));
    }

    public function testManifestDependencyAstAuditDetectsMissingPackagesAndIgnoresCommentsAndStrings(): void
    {
        $analyzer = $this->analyzer();
        $owners = new ManifestRecipeOwners(
            ['Button' => 'button', 'Card' => 'card'],
            [
                'layouts/auth.html.twig' => 'layouts',
                'form/uxor_layout.html.twig' => 'form-theme',
                'partials/box.html.twig' => 'box',
                'wrappers/frame.html.twig' => 'frame',
                'traits/shared.html.twig' => 'shared',
            ],
        );

        $cvaTemplate = "{%- props variant = 'brand' -%}\n{%- set s = html_cva(base: 'btn', variants: { variant: { brand: 'a' } }) -%}<div class=\"{{ s.apply({variant: variant}) }}\"></div>";
        $cvaAst = $analyzer->parse($cvaTemplate, 'sample/templates/components/Sample.html.twig');
        $cvaMissingExtra = $analyzer->auditManifestDependencies(
            $cvaAst,
            new ManifestAuditContext('sample/templates/components/Sample.html.twig', new ManifestDeclaration('sample', ['twig/html-extra:^3.24', 'symfony/ux-twig-component:^2.20'], []), $owners),
        );
        self::assertCount(1, $cvaMissingExtra['problems']);
        self::assertStringContainsString('twig/extra-bundle', $cvaMissingExtra['problems'][0]);

        $cvaHealthy = $analyzer->auditManifestDependencies(
            $cvaAst,
            new ManifestAuditContext('sample/templates/components/Sample.html.twig', new ManifestDeclaration('sample', ['twig/html-extra:^3.24', 'twig/extra-bundle:^3.24', 'symfony/ux-twig-component:^2.20'], []), $owners),
        );
        self::assertSame([], $cvaHealthy['problems']);

        $richTemplate = <<<'TWIG'
        {%- extends 'layouts/auth.html.twig' -%}
        {%- use 'traits/shared.html.twig' -%}
        {%- block body -%}
            {%- form_theme form 'form/uxor_layout.html.twig' -%}
            {%- include 'partials/box.html.twig' -%}
            {%- embed 'wrappers/frame.html.twig' -%}
                {%- block inner -%}
                    <a href="{{ href|uxor_safe_url }}" class="{{ 'p-2'|tailwind_classes }}">
                        {{ ux_icon('lucide:check') }}
                        <twig:Button>Go</twig:Button>
                    </a>
                {%- endblock -%}
            {%- endembed -%}
        {%- endblock -%}
        TWIG;
        $richAst = $analyzer->parse($richTemplate, 'sample/templates/pages/rich.html.twig');
        $richMissing = $analyzer->auditManifestDependencies(
            $richAst,
            new ManifestAuditContext('sample/templates/pages/rich.html.twig', new ManifestDeclaration('sample', [], []), $owners),
        );
        self::assertSame(['symfony/ux-icons', 'tales-from-a-dev/twig-tailwind-extra'], $richMissing['requiredComposer']);
        self::assertSame(['attributes', 'box', 'button', 'form-theme', 'frame', 'layouts', 'shared'], $richMissing['requiredRecipes']);
        self::assertCount(9, $richMissing['problems']);

        $richHealthy = $analyzer->auditManifestDependencies(
            $richAst,
            new ManifestAuditContext(
                'sample/templates/pages/rich.html.twig',
                new ManifestDeclaration('sample', ['symfony/ux-icons:^2.20', 'tales-from-a-dev/twig-tailwind-extra:^1.3'], ['attributes', 'box', 'button', 'form-theme', 'frame', 'layouts', 'shared']),
                $owners,
            ),
        );
        self::assertSame([], $richHealthy['problems']);

        $commentAndStringTemplate = <<<'TWIG'
        {# <form method="post" action="/evil"></form> {{ ux_icon('tabler:skull') }} {{ html_cva() }} {{ 'a'|tailwind_classes }} <twig:Button /> {% extends 'layouts/auth.html.twig' %} #}
        {%- set literal = "html_cva() ux_icon('tabler:skull') <twig:Button /> <form method='post' action='/evil'></form>" -%}
        <p>{{ literal }}</p>
        TWIG;
        $controlAst = $analyzer->parse($commentAndStringTemplate, 'sample/templates/components/Control.html.twig');
        $controlDepAudit = $analyzer->auditManifestDependencies(
            $controlAst,
            new ManifestAuditContext('sample/templates/components/Control.html.twig', new ManifestDeclaration('sample', [], []), $owners),
        );
        self::assertSame([], $controlDepAudit['requiredComposer']);
        self::assertSame([], $controlDepAudit['requiredRecipes']);
        self::assertSame([], $controlDepAudit['problems']);
        self::assertSame([], $analyzer->postFormProblems($controlAst, 'sample/templates/components/Control.html.twig'));
        self::assertSame(['checked' => 0, 'problems' => []], $analyzer->auditIcons($controlAst, 'sample/templates/components/Control.html.twig'));
    }

    public function testManifestDependencyAstAuditTracksDynamicComponentVariablesAndFormThemeBlocks(): void
    {
        $analyzer = $this->analyzer();
        $owners = new ManifestRecipeOwners(['Button' => 'button', 'Card' => 'card'], []);

        $varCompAst = $analyzer->parse("{%- set cmp = 'Button' -%}{{ component(cmp) }}", 'sample/templates/pages/var_comp.html.twig');
        $varCompMissing = $analyzer->auditManifestDependencies(
            $varCompAst,
            new ManifestAuditContext('sample/templates/pages/var_comp.html.twig', new ManifestDeclaration('sample', [], []), $owners),
        );
        self::assertSame(['button'], $varCompMissing['requiredRecipes']);
        self::assertCount(1, $varCompMissing['problems']);
        self::assertStringContainsString('missing direct recipe dependency "button"', $varCompMissing['problems'][0]);

        $varCompHealthy = $analyzer->auditManifestDependencies(
            $varCompAst,
            new ManifestAuditContext('sample/templates/pages/var_comp.html.twig', new ManifestDeclaration('sample', [], ['button']), $owners),
        );
        self::assertSame([], $varCompHealthy['problems']);

        $varIconCompAst = $analyzer->parse("{%- set icon_cmp = 'ux:icon' -%}{{ component(icon_cmp, {name: 'lucide:check'}) }}", 'sample/templates/pages/var_icon.html.twig');
        $varIconMissing = $analyzer->auditManifestDependencies(
            $varIconCompAst,
            new ManifestAuditContext('sample/templates/pages/var_icon.html.twig', new ManifestDeclaration('sample', [], []), $owners),
        );
        self::assertSame(['symfony/ux-icons'], $varIconMissing['requiredComposer']);
        self::assertCount(1, $varIconMissing['problems']);
        self::assertStringContainsString('symfony/ux-icons', $varIconMissing['problems'][0]);

        $unknownCompAst = $analyzer->parse('{{ component(unknown_var) }}', 'sample/templates/pages/unknown_comp.html.twig');
        $unknownCompAudit = $analyzer->auditManifestDependencies(
            $unknownCompAst,
            new ManifestAuditContext('sample/templates/pages/unknown_comp.html.twig', new ManifestDeclaration('sample', [], []), $owners),
        );
        self::assertNotSame([], $unknownCompAudit['problems']);
        self::assertStringContainsString('unbound variable "unknown_var"', $unknownCompAudit['problems'][0]);

        $formThemeSource = file_get_contents($this->repoRoot().'/form-theme/templates/form/uxor_layout.html.twig');
        self::assertIsString($formThemeSource);
        $formThemeAst = $analyzer->parse($formThemeSource, 'form-theme/templates/form/uxor_layout.html.twig');
        $formThemeOwners = [
            'FormField' => 'form-field',
            'Input' => 'input',
            'Select' => 'select',
            'Textarea' => 'textarea',
            'Checkbox' => 'checkbox',
            'Radio' => 'radio',
            'Label' => 'label',
            'Button' => 'button',
        ];
        $formThemeMissingDynamic = $analyzer->auditManifestDependencies(
            $formThemeAst,
            new ManifestAuditContext(
                'form-theme/templates/form/uxor_layout.html.twig',
                new ManifestDeclaration('form-theme', ['symfony/form', 'tales-from-a-dev/twig-tailwind-extra:^1.3.0'], ['attributes', 'form-field', 'select', 'textarea', 'label', 'button']),
                new ManifestRecipeOwners($formThemeOwners, [], self::OPTIONAL_FORM_THEME_WIDGET_HOOKS),
            ),
        );
        self::assertContains('input', $formThemeMissingDynamic['requiredRecipes']);
        self::assertContains('checkbox', $formThemeMissingDynamic['requiredRecipes']);
        self::assertContains('radio', $formThemeMissingDynamic['requiredRecipes']);
        self::assertCount(3, $formThemeMissingDynamic['problems']);
        self::assertStringContainsString('"checkbox"', implode("\n", $formThemeMissingDynamic['problems']));
        self::assertStringContainsString('"input"', implode("\n", $formThemeMissingDynamic['problems']));
        self::assertStringContainsString('"radio"', implode("\n", $formThemeMissingDynamic['problems']));
    }

    public function testManifestDrivenTemplateDiscoveryAuditsNonStandardCopyFilesSources(): void
    {
        $scratchRoot = sys_get_temp_dir().'/uxor-ast-manifest-'.bin2hex(random_bytes(8));
        try {
            $files = [
                'dir-mapped/manifest.json' => json_encode([
                    'copy-files' => [
                        'views/' => 'templates/',
                        'assets/' => 'assets/',
                    ],
                ], \JSON_THROW_ON_ERROR),
                'dir-mapped/views/components/UnsafeDir.html.twig' => '<form method="post" action="{{ raw }}"></form>',
                'dir-mapped/assets/app.js' => 'export default {};',
                'file-mapped/manifest.json' => json_encode([
                    'copy-files' => [
                        'alt/form.html.twig' => 'templates/components/Form.html.twig',
                    ],
                ], \JSON_THROW_ON_ERROR),
                'file-mapped/alt/form.html.twig' => '<form method="p&#111;st" action="{{ raw }}"></form>',
                'placeholder-mapped/manifest.json' => json_encode([
                    'copy-files' => [
                        'custom/' => '%COMPONENTS_DIR%/',
                    ],
                ], \JSON_THROW_ON_ERROR),
                'placeholder-mapped/custom/Safe.html.twig' => "<form method=\"post\" action=\"{{ path('app_submit') }}\"></form>",
            ];

            foreach ($files as $relPath => $content) {
                $absPath = $scratchRoot.'/'.$relPath;
                $dir = \dirname($absPath);
                if (!is_dir($dir)) {
                    self::assertTrue(mkdir($dir, 0o777, true));
                }
                self::assertNotFalse(file_put_contents($absPath, $content));
            }

            $discovered = RecipeTemplateDiscovery::fromManifests($scratchRoot);
            self::assertSame(
                [
                    'dir-mapped/views/components/UnsafeDir.html.twig',
                    'file-mapped/alt/form.html.twig',
                    'placeholder-mapped/custom/Safe.html.twig',
                ],
                array_keys($discovered),
            );

            $analyzer = $this->analyzer();
            $problemsByPath = [];
            foreach ($discovered as $relPath => $source) {
                $ast = $analyzer->parse($source, $relPath);
                $problemsByPath[$relPath] = $analyzer->postFormProblems($ast, $relPath);
            }

            self::assertNotSame([], $problemsByPath['dir-mapped/views/components/UnsafeDir.html.twig']);
            self::assertStringContainsString('uxor_safe_url', implode("\n", $problemsByPath['dir-mapped/views/components/UnsafeDir.html.twig']));
            self::assertNotSame([], $problemsByPath['file-mapped/alt/form.html.twig']);
            self::assertStringContainsString('uxor_safe_url', implode("\n", $problemsByPath['file-mapped/alt/form.html.twig']));
            self::assertSame([], $problemsByPath['placeholder-mapped/custom/Safe.html.twig']);
        } finally {
            RecipeTemplateDiscovery::removeDirectory($scratchRoot);
        }
    }
}
