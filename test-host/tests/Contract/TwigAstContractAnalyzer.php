<?php

declare(strict_types=1);

namespace App\Tests\Contract;

use App\Tests\Contract\Support\AstSimpleCollector;
use App\Tests\Contract\Support\AuditRun;
use App\Tests\Contract\Support\BranchState;
use App\Tests\Contract\Support\DependencyAccumulator;
use App\Tests\Contract\Support\DependencyHeaderCollector;
use App\Tests\Contract\Support\DependencyNodeWalker;
use App\Tests\Contract\Support\ManifestAuditContext;
use App\Tests\Contract\Support\ManifestDependencyAuditor;
use App\Tests\Contract\Support\TwigAstWalker;
use Symfony\UX\TwigComponent\Twig\PropsNode;
use Twig\Environment;
use Twig\Node\ModuleNode;
use Twig\Node\Node;
use Twig\Source;

/**
 * Walks real parsed Twig ASTs (including UX TwigComponent embedded templates and blocks) to verify
 * template security and contract invariants without fragile regex heuristics.
 *
 * @phpstan-type VersionMap array<string, int>
 * @phpstan-type Binding array{kind: 'expr', expr: Node, versions: VersionMap}|array{kind: 'phi', keys: list<string>}|array{kind: 'opaque'}
 * @phpstan-type VersionBindings array<string, Binding>
 * @phpstan-type Assumption array{expr: Node, truthy: bool, versions: VersionMap}
 * @phpstan-type TagPart array{kind: 'text', text: string}|array{kind: 'expr', node: Node, versions: VersionMap}|array{kind: 'dynamic'}
 * @phpstan-type ParsedAttributes array{attributes: array<array-key, list<list<TagPart>>>, hasDynamicAttributeName: bool, dynamicAttributeExpressions: list<Node>}
 * @phpstan-type InlineBranch array{attributes: array<array-key, list<list<TagPart>>>, hasDynamicAttributeName: bool, dynamicAttributeExpressions: list<Node>, assumptions: list<Assumption>}
 * @phpstan-type FormActionVariant array{actions: list<list<TagPart>>, inlineAssumptions: list<Assumption>}
 * @phpstan-type FormContext array{line: int, isPostCapable: bool, unconditionallyOpen: bool, id: ?string, actionVariants: list<FormActionVariant>, postActionVariants: list<FormActionVariant>, hasActionProblems: bool}
 * @phpstan-type RawBranch array{parts: list<TagPart>, assumptions: list<Assumption>}
 * @phpstan-type RawExpansion array{branches: list<RawBranch>, overflow: bool, unverifiableReasons: list<string>}
 * @phpstan-type RawTarget array{expr: Node, assumptions: list<Assumption>, line: int, conditional: bool}
 * @phpstan-type ComponentNameResolution array{names: list<string>, unresolved: bool, reason: ?string}
 * @phpstan-type UnresolvedComponentRef array{line: int, reason: string}
 * @phpstan-type IncludeRef array{template: string, ignoreMissing: bool}
 * @phpstan-type TemplateDependencies array{
 *     functions: list<string>,
 *     filters: list<string>,
 *     components: list<string>,
 *     unresolvedComponents: list<UnresolvedComponentRef>,
 *     hasProps: bool,
 *     extends: list<string>,
 *     uses: list<string>,
 *     embeds: list<string>,
 *     formThemes: list<string>,
 *     includes: list<IncludeRef>,
 * }
 */
final class TwigAstContractAnalyzer
{
    public function __construct(
        private readonly Environment $twig,
    ) {
    }

    public function parse(string $source, string $name): ModuleNode
    {
        return $this->twig->parse($this->twig->tokenize(new Source($source, $name, $name)));
    }

    /**
     * Collect every `|raw` FilterExpression across a parsed template and its embedded component blocks.
     *
     * @return list<int> 1-based template line numbers
     */
    public function findRawFilters(ModuleNode $module): array
    {
        return AstSimpleCollector::findRawFilters($module);
    }

    /**
     * Collect every `{% autoescape false %}` block across a parsed template and its embedded blocks.
     *
     * @return list<int> 1-based template line numbers
     */
    public function findAutoescapeOff(ModuleNode $module): array
    {
        return AstSimpleCollector::findAutoescapeOff($module);
    }

    /**
     * Collect every `{% props ... %}` AST node in a parsed template.
     *
     * @return list<PropsNode>
     */
    public function findPropsNodes(ModuleNode $module): array
    {
        return AstSimpleCollector::findPropsNodes($module);
    }

    /**
     * Verify every POST-capable `<form>`, `<button>`, and `<input>` binds its POST target to a literal
     * `path(...)` route or a guarded `|uxor_safe_url('same_origin', null)` expression.
     *
     * @return array{checked: int, problems: list<string>}
     */
    public function auditPostForms(ModuleNode $module, string $templatePath): array
    {
        $run = new AuditRun('forms', $templatePath);
        TwigAstWalker::walkModule($module, new BranchState($module), $run);

        return ['checked' => $run->checked, 'problems' => $run->problems];
    }

    /**
     * @return list<string>
     */
    public function postFormProblems(ModuleNode $module, string $templatePath): array
    {
        return $this->auditPostForms($module, $templatePath)['problems'];
    }

    /**
     * Verify every `ux_icon(...)` call and `<twig:ux:icon>` / `component('ux:icon', ...)` usage
     * across a parsed Twig AST resolves statically to full `lucide:*` icon names.
     *
     * @return array{checked: int, problems: list<string>}
     */
    public function auditIcons(ModuleNode $module, string $templatePath): array
    {
        $run = new AuditRun('icons', $templatePath);
        TwigAstWalker::walkModule($module, new BranchState($module), $run);

        return ['checked' => $run->checked, 'problems' => $run->problems];
    }

    /**
     * Extract all functions, filters, component usages, `{% props %}` presence, and template
     * references (`extends`, `use`, `embed`, `form_theme`, `include`) from a real parsed Twig AST.
     *
     * @return TemplateDependencies
     */
    public function extractTemplateDependencies(ModuleNode $module): array
    {
        $acc = new DependencyAccumulator();
        DependencyHeaderCollector::collect($module, $acc, false);
        DependencyNodeWalker::walk($module, $acc);

        $run = new AuditRun('deps', '');
        TwigAstWalker::walkModule($module, new BranchState($module), $run);

        return $acc->toTemplateDependencies($run);
    }

    /**
     * Audit a parsed template's real Twig AST dependencies against its recipe's declared
     * `manifest.json` Composer packages and direct recipe dependencies.
     *
     * @return array{requiredComposer: list<string>, requiredRecipes: list<string>, problems: list<string>}
     */
    public function auditManifestDependencies(ModuleNode $module, ManifestAuditContext $context): array
    {
        return ManifestDependencyAuditor::audit($this->extractTemplateDependencies($module), $context);
    }
}
