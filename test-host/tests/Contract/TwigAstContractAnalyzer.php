<?php

declare(strict_types=1);

namespace App\Tests\Contract;

use Symfony\Bridge\Twig\Node\FormThemeNode;
use Symfony\UX\TwigComponent\Twig\ComponentNode;
use Symfony\UX\TwigComponent\Twig\PropsNode;
use Twig\Environment;
use Twig\Node\AutoEscapeNode;
use Twig\Node\BlockNode;
use Twig\Node\BlockReferenceNode;
use Twig\Node\BodyNode;
use Twig\Node\CaptureNode;
use Twig\Node\DoNode;
use Twig\Node\EmbedNode;
use Twig\Node\Expression\ArrayExpression;
use Twig\Node\Expression\BlockReferenceExpression;
use Twig\Node\Expression\Binary\AndBinary;
use Twig\Node\Expression\Binary\ConcatBinary;
use Twig\Node\Expression\Binary\ElvisBinary;
use Twig\Node\Expression\Binary\EqualBinary;
use Twig\Node\Expression\Binary\NotEqualBinary;
use Twig\Node\Expression\Binary\NotSameAsBinary;
use Twig\Node\Expression\Binary\NullCoalesceBinary;
use Twig\Node\Expression\Binary\OrBinary;
use Twig\Node\Expression\Binary\SameAsBinary;
use Twig\Node\Expression\ConditionalExpression;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\Filter\DefaultFilter;
use Twig\Node\Expression\Filter\EscapeFilter;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\FunctionExpression;
use Twig\Node\Expression\GetAttrExpression;
use Twig\Node\Expression\NameExpression;
use Twig\Node\Expression\Ternary\ConditionalTernary;
use Twig\Node\Expression\Test\NullTest;
use Twig\Node\Expression\Test\SameasTest;
use Twig\Node\Expression\Test\TrueTest;
use Twig\Node\Expression\TestExpression;
use Twig\Node\Expression\Unary\NotUnary;
use Twig\Node\Expression\Unary\SpreadUnary;
use Twig\Node\Expression\Variable\AssignContextVariable;
use Twig\Node\Expression\Variable\ContextVariable;
use Twig\Node\ForNode;
use Twig\Node\IfNode;
use Twig\Node\IncludeNode;
use Twig\Node\ModuleNode;
use Twig\Node\Node;
use Twig\Node\Nodes;
use Twig\Node\PrintNode;
use Twig\Node\SetNode;
use Twig\Node\TextNode;
use Twig\Node\WithNode;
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
 * @phpstan-type ParsedAttributes array{attributes: array<string, list<list<TagPart>>>, hasDynamicAttributeName: bool, dynamicAttributeExpressions: list<Node>}
 * @phpstan-type InlineBranch array{attributes: array<string, list<list<TagPart>>>, hasDynamicAttributeName: bool, dynamicAttributeExpressions: list<Node>, assumptions: list<Assumption>}
 * @phpstan-type OpenTag array{tag: 'form'|'button'|'input', line: int, parts: list<TagPart>, quote: ?string, conditionalGroups: list<list<InlineBranch>>}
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
    private const int MAX_RAW_BRANCHES = 16;

    private int $nextVersion = 0;

    /** @var 'forms'|'icons'|'deps' */
    private string $walkMode = 'forms';

    private bool $autoescapeOff = false;

    /** @var array<string, true> */
    private array $activeBlocks = [];

    /** @var array<string, true> */
    private array $depComponents = [];

    /** @var array<string, UnresolvedComponentRef> */
    private array $depUnresolvedComponents = [];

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
        $lines = [];
        $this->collectRawFilters($module, $lines);

        return $lines;
    }

    /**
     * Collect every `{% autoescape false %}` block across a parsed template and its embedded blocks.
     *
     * @return list<int> 1-based template line numbers
     */
    public function findAutoescapeOff(ModuleNode $module): array
    {
        $lines = [];
        $this->collectAutoescapeOff($module, $lines);

        return $lines;
    }

    /**
     * Collect every `{% props ... %}` AST node in a parsed template.
     *
     * @return list<PropsNode>
     */
    public function findPropsNodes(ModuleNode $module): array
    {
        $nodes = [];
        $this->collectPropsNodes($module, $nodes);

        return $nodes;
    }

    /**
     * Verify every POST-capable `<form>` (including entity-encoded, dynamic, or conditionally emitted
     * `method` / dynamic attributes not provably static `get` or `dialog`) and every POST-capable
     * `<button>` / `<input>` (`formaction` / `formmethod` overrides) binds its POST target to either
     * a literal `path(...)` route or a `|uxor_safe_url('same_origin', null)` expression enclosed in
     * an `IfNode` branch that logically proves the target expression is non-null (distinguishing
     * truthy branches from `else` branches and closed `endif` scopes).
     *
     * @return array{checked: int, problems: list<string>}
     */
    public function auditPostForms(ModuleNode $module, string $templatePath): array
    {
        $this->nextVersion = 0;
        $this->walkMode = 'forms';
        $this->autoescapeOff = false;
        $this->activeBlocks = [];
        $checked = 0;
        $problems = [];
        /** @var VersionBindings $versionBindings */
        $versionBindings = [];
        $this->walkModule($module, $templatePath, [], $versionBindings, [], [], [], $checked, $problems);

        return ['checked' => $checked, 'problems' => $problems];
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
     * across a parsed Twig AST resolves statically to full `lucide:*` icon names (including every
     * branch of conditionals, Elvis `a ?: b`, null coalescing `a ?? b`, `|default`, SSA-tracked
     * variables, and lookup maps), while rejecting dynamic concatenation, mutating filters, and
     * unresolvable expressions.
     *
     * @return array{checked: int, problems: list<string>}
     */
    public function auditIcons(ModuleNode $module, string $templatePath): array
    {
        $this->nextVersion = 0;
        $this->walkMode = 'icons';
        $this->autoescapeOff = false;
        $this->activeBlocks = [];
        $checked = 0;
        $problems = [];
        /** @var VersionBindings $versionBindings */
        $versionBindings = [];
        $this->walkModule($module, $templatePath, [], $versionBindings, [], [], [], $checked, $problems);

        return ['checked' => $checked, 'problems' => $problems];
    }

    /**
     * Extract all functions, filters, component usages, `{% props %}` presence, and template
     * references (`extends`, `use`, `embed`, `form_theme`, `include`) from a real parsed Twig AST.
     *
     * @return TemplateDependencies
     */
    public function extractTemplateDependencies(ModuleNode $module): array
    {
        /** @var array<string, true> $functions */
        $functions = [];
        /** @var array<string, true> $filters */
        $filters = [];
        /** @var array<string, true> $components */
        $components = [];
        $hasProps = false;
        /** @var array<string, true> $extends */
        $extends = [];
        /** @var array<string, true> $uses */
        $uses = [];
        /** @var array<string, true> $embeds */
        $embeds = [];
        /** @var array<string, true> $formThemes */
        $formThemes = [];
        /** @var array<string, IncludeRef> $includesByKey */
        $includesByKey = [];
        /** @var array<int|string, true> $embedIndices */
        $embedIndices = [];

        $this->collectModuleHeaderDependencies($module, $extends, $uses, false, $embeds);
        $this->walkDependencyNode(
            $module,
            $functions,
            $filters,
            $hasProps,
            $extends,
            $uses,
            $embeds,
            $formThemes,
            $includesByKey,
            $embedIndices,
        );

        $this->nextVersion = 0;
        $this->walkMode = 'deps';
        $this->autoescapeOff = false;
        $this->activeBlocks = [];
        $this->depComponents = [];
        $this->depUnresolvedComponents = [];
        $checked = 0;
        $problems = [];
        /** @var VersionBindings $versionBindings */
        $versionBindings = [];
        $this->walkModule($module, '', [], $versionBindings, [], [], [], $checked, $problems);

        foreach (array_keys($this->depComponents) as $compName) {
            $components[$compName] = true;
        }
        $unresolvedComponents = array_values($this->depUnresolvedComponents);
        usort($unresolvedComponents, static fn (array $a, array $b): int => ($a['line'] <=> $b['line']) ?: ($a['reason'] <=> $b['reason']));

        $fnList = array_keys($functions);
        sort($fnList);
        $filterList = array_keys($filters);
        sort($filterList);
        $componentList = array_keys($components);
        sort($componentList);
        $extendsList = array_keys($extends);
        sort($extendsList);
        $usesList = array_keys($uses);
        sort($usesList);
        $embedsList = array_keys($embeds);
        sort($embedsList);
        $formThemesList = array_keys($formThemes);
        sort($formThemesList);
        ksort($includesByKey);

        return [
            'functions' => $fnList,
            'filters' => $filterList,
            'components' => $componentList,
            'unresolvedComponents' => $unresolvedComponents,
            'hasProps' => $hasProps,
            'extends' => $extendsList,
            'uses' => $usesList,
            'embeds' => $embedsList,
            'formThemes' => $formThemesList,
            'includes' => array_values($includesByKey),
        ];
    }

    /**
     * Audit a parsed template's real Twig AST dependencies against its recipe's declared
     * `manifest.json` Composer packages and direct recipe dependencies.
     *
     * @param list<string> $declaredComposerPackages
     * @param list<string> $declaredRecipeDeps
     * @param array<string, string> $componentOwners
     * @param array<string, string> $templateOwners
     * @param list<string> $optionalIncludedTemplates
     * @return array{requiredComposer: list<string>, requiredRecipes: list<string>, problems: list<string>}
     */
    public function auditManifestDependencies(
        ModuleNode $module,
        string $templatePath,
        string $recipeName,
        array $declaredComposerPackages,
        array $declaredRecipeDeps,
        array $componentOwners,
        array $templateOwners,
        array $optionalIncludedTemplates = [],
    ): array {
        $deps = $this->extractTemplateDependencies($module);

        /** @var array<string, true> $requiredComposer */
        $requiredComposer = [];
        /** @var array<string, true> $requiredRecipes */
        $requiredRecipes = [];

        if (\in_array('html_cva', $deps['functions'], true) || \in_array('cva', $deps['functions'], true)) {
            $requiredComposer['twig/html-extra'] = true;
            $requiredComposer['twig/extra-bundle'] = true;
        }

        if (\in_array('ux_icon', $deps['functions'], true) || \in_array('ux:icon', $deps['components'], true)) {
            $requiredComposer['symfony/ux-icons'] = true;
        }

        if (
            \in_array('tailwind_classes', $deps['filters'], true)
            || \in_array('tailwind_merge', $deps['filters'], true)
            || \in_array('tailwind_classes', $deps['functions'], true)
            || \in_array('tailwind_merge', $deps['functions'], true)
        ) {
            $requiredComposer['tales-from-a-dev/twig-tailwind-extra'] = true;
        }

        $intlNames = ['format_date', 'format_datetime', 'format_time', 'format_number', 'format_currency'];
        foreach ($intlNames as $intlName) {
            if (\in_array($intlName, $deps['filters'], true) || \in_array($intlName, $deps['functions'], true)) {
                $requiredComposer['twig/intl-extra'] = true;
                $requiredComposer['twig/extra-bundle'] = true;
                break;
            }
        }

        $hasNonIconComponent = false;
        foreach ($deps['components'] as $componentName) {
            if ('ux:icon' === $componentName) {
                continue;
            }
            $hasNonIconComponent = true;
            if (isset($componentOwners[$componentName]) && $componentOwners[$componentName] !== $recipeName) {
                $requiredRecipes[$componentOwners[$componentName]] = true;
            }
        }

        $normalizedTemplatePath = str_replace('\\', '/', $templatePath);
        $isComponentTemplate = str_contains($normalizedTemplatePath, '/templates/components/')
            || str_starts_with($normalizedTemplatePath, 'templates/components/');
        if ($isComponentTemplate && ($deps['hasProps'] || $hasNonIconComponent)) {
            $requiredComposer['symfony/ux-twig-component'] = true;
        }

        if (
            'attributes' !== $recipeName
            && (\in_array('uxor_safe_attributes', $deps['filters'], true) || \in_array('uxor_safe_url', $deps['filters'], true))
        ) {
            $requiredRecipes['attributes'] = true;
        }

        foreach (array_merge($deps['extends'], $deps['uses'], $deps['embeds'], $deps['formThemes']) as $tplRef) {
            if (isset($templateOwners[$tplRef]) && $templateOwners[$tplRef] !== $recipeName) {
                $requiredRecipes[$templateOwners[$tplRef]] = true;
            }
        }

        foreach ($deps['includes'] as $includeRef) {
            if ($includeRef['ignoreMissing'] || \in_array($includeRef['template'], $optionalIncludedTemplates, true)) {
                continue;
            }
            if (isset($templateOwners[$includeRef['template']]) && $templateOwners[$includeRef['template']] !== $recipeName) {
                $requiredRecipes[$templateOwners[$includeRef['template']]] = true;
            }
        }

        /** @var array<string, true> $declaredComposerMap */
        $declaredComposerMap = [];
        foreach ($declaredComposerPackages as $entry) {
            $colon = strpos($entry, ':');
            $pkgName = false === $colon ? trim($entry) : trim(substr($entry, 0, $colon));
            if ('' !== $pkgName) {
                $declaredComposerMap[$pkgName] = true;
            }
        }

        /** @var array<string, true> $declaredRecipeMap */
        $declaredRecipeMap = [];
        foreach ($declaredRecipeDeps as $dep) {
            $declaredRecipeMap[$dep] = true;
        }

        $requiredComposerList = array_keys($requiredComposer);
        sort($requiredComposerList);
        $requiredRecipesList = array_keys($requiredRecipes);
        sort($requiredRecipesList);

        $problems = [];
        foreach ($requiredComposerList as $pkg) {
            if (!isset($declaredComposerMap[$pkg])) {
                $problems[] = \sprintf(
                    '%s (%s/manifest.json): missing direct composer dependency "%s" required by Twig AST',
                    $templatePath,
                    $recipeName,
                    $pkg,
                );
            }
        }
        foreach ($requiredRecipesList as $dep) {
            if (!isset($declaredRecipeMap[$dep])) {
                $problems[] = \sprintf(
                    '%s (%s/manifest.json): missing direct recipe dependency "%s" required by Twig AST',
                    $templatePath,
                    $recipeName,
                    $dep,
                );
            }
        }
        foreach ($deps['unresolvedComponents'] as $unresolved) {
            $problems[] = \sprintf(
                '%s:%d (%s/manifest.json): dynamic component() name cannot be statically resolved for dependency audit (%s)',
                $templatePath,
                $unresolved['line'],
                $recipeName,
                $unresolved['reason'],
            );
        }

        return [
            'requiredComposer' => $requiredComposerList,
            'requiredRecipes' => $requiredRecipesList,
            'problems' => $problems,
        ];
    }

    /**
     * @param list<int> $lines
     */
    private function collectRawFilters(Node $node, array &$lines): void
    {
        if ($node instanceof FilterExpression && 'raw' === $this->filterName($node)) {
            $lines[] = $node->getTemplateLine();
        }

        foreach ($node as $child) {
            $this->collectRawFilters($child, $lines);
        }

        if ($node instanceof ModuleNode) {
            foreach ($this->embeddedTemplates($node) as $embedded) {
                $this->collectRawFilters($embedded, $lines);
            }
        }
    }

    /**
     * @param list<int> $lines
     */
    private function collectAutoescapeOff(Node $node, array &$lines): void
    {
        if ($node instanceof AutoEscapeNode && false === $node->getAttribute('value')) {
            $lines[] = $node->getTemplateLine();
        }

        foreach ($node as $child) {
            $this->collectAutoescapeOff($child, $lines);
        }

        if ($node instanceof ModuleNode) {
            foreach ($this->embeddedTemplates($node) as $embedded) {
                $this->collectAutoescapeOff($embedded, $lines);
            }
        }
    }

    /**
     * @param list<PropsNode> $propsNodes
     */
    private function collectPropsNodes(Node $node, array &$propsNodes): void
    {
        if ($node instanceof PropsNode) {
            $propsNodes[] = $node;
        }

        foreach ($node as $child) {
            $this->collectPropsNodes($child, $propsNodes);
        }

        if ($node instanceof ModuleNode) {
            foreach ($this->embeddedTemplates($node) as $embedded) {
                $this->collectPropsNodes($embedded, $propsNodes);
            }
        }
    }

    /**
     * @return list<ModuleNode>
     */
    private function embeddedTemplates(ModuleNode $module): array
    {
        if (!$module->hasAttribute('embedded_templates')) {
            return [];
        }

        $raw = $module->getAttribute('embedded_templates');
        if (!is_iterable($raw)) {
            return [];
        }

        $out = [];
        foreach ($raw as $candidate) {
            if ($candidate instanceof ModuleNode) {
                $out[] = $candidate;
            }
        }

        return $out;
    }

    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param array<int|string, ModuleNode> $embeddedByIndex
     * @param list<string> $problems
     */
    private function walkModule(
        ModuleNode $module,
        string $templatePath,
        array $versions,
        array &$versionBindings,
        array $assumptions,
        array $formStack,
        array $embeddedByIndex,
        int &$checked,
        array &$problems,
    ): void {
        $localEmbedded = [];
        foreach ($this->embeddedTemplates($module) as $embedded) {
            $index = $embedded->getAttribute('index');
            if (\is_int($index) || \is_string($index)) {
                $embeddedByIndex[$index] = $embedded;
                $localEmbedded[$index] = $embedded;
            }
        }

        /** @var array<int|string, true> $visitedEmbedded */
        $visitedEmbedded = [];
        /** @var array<string, true> $visitedBlocks */
        $visitedBlocks = [];

        $bodyVersions = $versions;
        $bodyFormStack = $formStack;
        $body = $module->getNode('body');
        $this->walkSequence(
            $this->flattenSequence($body),
            $module,
            $templatePath,
            $bodyVersions,
            $versionBindings,
            $assumptions,
            $bodyFormStack,
            $embeddedByIndex,
            $visitedEmbedded,
            $visitedBlocks,
            $checked,
            $problems,
        );

        // Visit any blocks defined on this module that were not already visited through a BlockReferenceNode
        // (for example `<twig:block name="confirm">` inside an embedded component or blocks in extending templates).
        // Walk entry blocks before helper blocks that are invoked via local `block('name')` calls so caller
        // SSA variable bindings reach helper blocks first.
        $blocks = $module->getNode('blocks');
        /** @var array<string, true> $locallyCalledBlocks */
        $locallyCalledBlocks = [];
        foreach ($blocks as $blockBody) {
            foreach ($this->collectLocalBlockCallNames($blockBody) as $calledName) {
                if ($blocks->hasNode($calledName)) {
                    $locallyCalledBlocks[$calledName] = true;
                }
            }
        }
        foreach ([false, true] as $includeLocallyCalled) {
            foreach ($blocks as $blockName => $blockBody) {
                $key = (string) $blockName;
                if (isset($visitedBlocks[$key])) {
                    continue;
                }
                if (!$includeLocallyCalled && isset($locallyCalledBlocks[$key])) {
                    continue;
                }
                $visitedBlocks[$key] = true;
                $blockVersions = $bodyVersions;
                $blockFormStack = $formStack;
                $this->walkSequence(
                    $this->flattenSequence($blockBody),
                    $module,
                    $templatePath,
                    $blockVersions,
                    $versionBindings,
                    $assumptions,
                    $blockFormStack,
                    $embeddedByIndex,
                    $visitedEmbedded,
                    $visitedBlocks,
                    $checked,
                    $problems,
                );
            }
        }

        $macros = $module->getNode('macros');
        foreach ($macros as $macro) {
            $macroVersions = [];
            $macroFormStack = [];
            $this->walkSequence(
                $this->flattenSequence($macro),
                $module,
                $templatePath,
                $macroVersions,
                $versionBindings,
                [],
                $macroFormStack,
                $embeddedByIndex,
                $visitedEmbedded,
                $visitedBlocks,
                $checked,
                $problems,
            );
        }

        // Fail-closed fallback: if any embedded template was not linked via a ComponentNode/EmbedNode, walk it too.
        foreach ($localEmbedded as $index => $embedded) {
            if (!isset($visitedEmbedded[$index])) {
                $this->walkModule($embedded, $templatePath, $bodyVersions, $versionBindings, $assumptions, $formStack, $embeddedByIndex, $checked, $problems);
            }
        }
    }

    /**
     * Flatten nested sequence wrappers (`BodyNode`, plain `Nodes`, `BlockNode`) into an ordered list of
     * statements while keeping control-flow and scoping nodes intact.
     *
     * @return list<Node>
     */
    private function flattenSequence(Node $node): array
    {
        if ($node instanceof BlockNode) {
            return $this->flattenSequence($node->getNode('body'));
        }

        if ($node instanceof BodyNode || $node::class === Nodes::class) {
            $out = [];
            foreach ($node as $child) {
                foreach ($this->flattenSequence($child) as $flat) {
                    $out[] = $flat;
                }
            }

            return $out;
        }

        return [$node];
    }

    /**
     * @param list<Node> $statements
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param array<int|string, ModuleNode> $embeddedByIndex
     * @param array<int|string, true> $visitedEmbedded
     * @param array<string, true> $visitedBlocks
     * @param list<string> $problems
     */
    private function walkSequence(
        array $statements,
        ModuleNode $currentModule,
        string $templatePath,
        array &$versions,
        array &$versionBindings,
        array $assumptions,
        array &$formStack,
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        /** @var OpenTag|null $openTag */
        $openTag = null;

        foreach ($statements as $stmt) {
            if ($stmt instanceof TextNode) {
                if ('forms' === $this->walkMode) {
                    $data = (string) $stmt->getAttribute('data');
                    $this->consumeHtmlText($data, $stmt->getTemplateLine(), $openTag, $templatePath, $versionBindings, $assumptions, $formStack, $checked, $problems);
                }
                continue;
            }

            if ($stmt instanceof PrintNode) {
                if ('forms' === $this->walkMode) {
                    $handledAsRaw = $this->auditRawPrintExpression(
                        $stmt->getNode('expr'),
                        $stmt->getTemplateLine(),
                        $openTag,
                        $templatePath,
                        $versions,
                        $versionBindings,
                        $assumptions,
                        $formStack,
                        $checked,
                        $problems,
                    );
                    if (!$handledAsRaw && null !== $openTag) {
                        $openTag['parts'][] = [
                            'kind' => 'expr',
                            'node' => $this->unwrapAutoEscape($stmt->getNode('expr')),
                            'versions' => $versions,
                        ];
                    }
                    $this->walkLocalBlockCalls($stmt->getNode('expr'), $currentModule, $templatePath, $versions, $versionBindings, $assumptions, $formStack, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                } else {
                    $this->scanExpressionForMode($stmt->getNode('expr'), $currentModule, $templatePath, $versions, $versionBindings, $assumptions, $formStack, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                }
                $this->invalidateInlineAssignments($stmt->getNode('expr'), $versions, $versionBindings);
                continue;
            }

            if ($stmt instanceof DoNode) {
                $this->scanExpressionForMode($stmt->getNode('expr'), $currentModule, $templatePath, $versions, $versionBindings, $assumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                $this->invalidateInlineAssignments($stmt->getNode('expr'), $versions, $versionBindings);
                continue;
            }

            if ($stmt instanceof PropsNode) {
                foreach ($stmt as $child) {
                    $this->scanExpressionForMode($child, $currentModule, $templatePath, $versions, $versionBindings, $assumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                }
                continue;
            }

            if ($stmt instanceof SetNode) {
                $assignedNames = $this->setNodeAssignedNames($stmt);
                if ((bool) $stmt->getAttribute('capture')) {
                    $values = $stmt->getNode('values');
                    $captureBody = $values instanceof CaptureNode ? $values->getNode('body') : $values;
                    $captureFormStack = [];
                    $this->walkSequence(
                        $this->flattenSequence($captureBody),
                        $currentModule,
                        $templatePath,
                        $versions,
                        $versionBindings,
                        $assumptions,
                        $captureFormStack,
                        $embeddedByIndex,
                        $visitedEmbedded,
                        $visitedBlocks,
                        $checked,
                        $problems,
                    );
                    foreach ($assignedNames as $varName) {
                        $this->assignOpaque($varName, $versions, $versionBindings);
                    }
                } else {
                    $rhsVersions = $versions;
                    $rawValues = $stmt->getNode('values');
                    /** @var list<Node> $values */
                    $values = [];
                    if ($rawValues::class === Nodes::class) {
                        foreach ($rawValues as $valueNode) {
                            $values[] = $valueNode;
                        }
                    } else {
                        $values[] = $rawValues;
                    }
                    foreach ($values as $valueNode) {
                        $this->scanExpressionForMode($valueNode, $currentModule, $templatePath, $rhsVersions, $versionBindings, $assumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                        $this->invalidateInlineAssignments($valueNode, $versions, $versionBindings);
                    }
                    foreach ($assignedNames as $idx => $varName) {
                        if (isset($values[$idx])) {
                            $this->assignExpression($varName, $values[$idx], $rhsVersions, $versions, $versionBindings);
                        } else {
                            $this->assignOpaque($varName, $versions, $versionBindings);
                        }
                    }
                }
                continue;
            }

            if (null !== $openTag) {
                $this->consumeStatementInsideOpenTag($stmt, $openTag, $currentModule, $versions, $versionBindings);
                continue;
            }

            if ($stmt instanceof IfNode) {
                $this->walkIfNode($stmt, $currentModule, $templatePath, $versions, $versionBindings, $assumptions, $formStack, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                continue;
            }

            if ($stmt instanceof ForNode) {
                $this->walkForNode($stmt, $currentModule, $templatePath, $versions, $versionBindings, $assumptions, $formStack, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                continue;
            }

            if ($stmt instanceof ComponentNode) {
                if ('icons' === $this->walkMode) {
                    $this->scanComponentNodeForIcons($stmt, $templatePath, $versions, $versionBindings, $assumptions, $checked, $problems);
                } elseif ('deps' === $this->walkMode) {
                    $this->scanComponentNodeForDeps($stmt, $versions, $versionBindings, $assumptions);
                }
                if ($stmt->hasNode('props')) {
                    $this->walkLocalBlockCalls($stmt->getNode('props'), $currentModule, $templatePath, $versions, $versionBindings, $assumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                }
                if ($stmt->hasAttribute('embedded_index')) {
                    $index = $stmt->getAttribute('embedded_index');
                    if ((\is_int($index) || \is_string($index)) && isset($embeddedByIndex[$index])) {
                        $visitedEmbedded[$index] = true;
                        $this->walkModule($embeddedByIndex[$index], $templatePath, $versions, $versionBindings, $assumptions, $formStack, $embeddedByIndex, $checked, $problems);
                    }
                }
                continue;
            }

            if ($stmt instanceof EmbedNode) {
                if ($stmt->hasNode('variables')) {
                    $this->scanExpressionForMode($stmt->getNode('variables'), $currentModule, $templatePath, $versions, $versionBindings, $assumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                }
                if ($stmt->hasAttribute('index')) {
                    $index = $stmt->getAttribute('index');
                    if ((\is_int($index) || \is_string($index)) && isset($embeddedByIndex[$index])) {
                        $visitedEmbedded[$index] = true;
                        $this->walkModule($embeddedByIndex[$index], $templatePath, $versions, $versionBindings, $assumptions, $formStack, $embeddedByIndex, $checked, $problems);
                    }
                }
                continue;
            }

            if ($stmt instanceof IncludeNode) {
                if ($stmt->hasNode('expr')) {
                    $this->scanExpressionForMode($stmt->getNode('expr'), $currentModule, $templatePath, $versions, $versionBindings, $assumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                }
                if ($stmt->hasNode('variables')) {
                    $this->scanExpressionForMode($stmt->getNode('variables'), $currentModule, $templatePath, $versions, $versionBindings, $assumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                }
                continue;
            }

            if ($stmt instanceof BlockReferenceExpression) {
                $this->scanExpressionForMode($stmt, $currentModule, $templatePath, $versions, $versionBindings, $assumptions, $formStack, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                $this->invalidateInlineAssignments($stmt, $versions, $versionBindings);
                continue;
            }

            if ($stmt instanceof BlockReferenceNode) {
                $blockName = (string) $stmt->getAttribute('name');
                $blocks = $currentModule->getNode('blocks');
                if ($blocks->hasNode($blockName) && !isset($visitedBlocks[$blockName])) {
                    $visitedBlocks[$blockName] = true;
                    $blockVersions = $versions;
                    $blockFormStack = $formStack;
                    $this->walkSequence(
                        $this->flattenSequence($blocks->getNode($blockName)),
                        $currentModule,
                        $templatePath,
                        $blockVersions,
                        $versionBindings,
                        $assumptions,
                        $blockFormStack,
                        $embeddedByIndex,
                        $visitedEmbedded,
                        $visitedBlocks,
                        $checked,
                        $problems,
                    );
                }
                continue;
            }

            if ($stmt instanceof WithNode) {
                $this->walkWithNode($stmt, $currentModule, $templatePath, $versions, $versionBindings, $assumptions, $formStack, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                continue;
            }

            if ($stmt instanceof AutoEscapeNode || $stmt instanceof CaptureNode) {
                if ($stmt->hasNode('body')) {
                    $prevAutoescapeOff = $this->autoescapeOff;
                    if ($stmt instanceof AutoEscapeNode) {
                        $this->autoescapeOff = false === $stmt->getAttribute('value');
                    }
                    try {
                        $this->walkSequence(
                            $this->flattenSequence($stmt->getNode('body')),
                            $currentModule,
                            $templatePath,
                            $versions,
                            $versionBindings,
                            $assumptions,
                            $formStack,
                            $embeddedByIndex,
                            $visitedEmbedded,
                            $visitedBlocks,
                            $checked,
                            $problems,
                        );
                    } finally {
                        $this->autoescapeOff = $prevAutoescapeOff;
                    }
                }
                continue;
            }

            // Recurse into any remaining wrapper nodes carrying sub-nodes.
            foreach ($stmt as $child) {
                $this->walkSequence(
                    $this->flattenSequence($child),
                    $currentModule,
                    $templatePath,
                    $versions,
                    $versionBindings,
                    $assumptions,
                    $formStack,
                    $embeddedByIndex,
                    $visitedEmbedded,
                    $visitedBlocks,
                    $checked,
                    $problems,
                );
            }
        }
    }

    /**
     * Walk an `IfNode`, propagating exact branch polarity and merging variable reassignments across
     * branches at `endif` so any variable mutated in any branch gets a fresh SSA version after `endif`:
     * - `if cond_0`: `cond_0` is true (evaluated under the pre-`if` variable versions)
     * - `elseif cond_k`: `cond_0 .. cond_{k-1}` are false AND `cond_k` is true
     * - `else`: `cond_0 .. cond_{n-1}` are all false
     * - After `endif`: none of the branch assumptions leak into subsequent siblings, and any variable
     *   assigned in any branch receives a fresh phi version.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param array<int|string, ModuleNode> $embeddedByIndex
     * @param array<int|string, true> $visitedEmbedded
     * @param array<string, true> $visitedBlocks
     * @param list<string> $problems
     */
    private function walkIfNode(
        IfNode $ifNode,
        ModuleNode $currentModule,
        string $templatePath,
        array &$versions,
        array &$versionBindings,
        array $assumptions,
        array &$formStack,
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        $tests = $ifNode->getNode('tests');
        $testCount = \count($tests);
        $entryVersions = $versions;
        $entryFormStack = $formStack;
        $priorFalseAssumptions = $assumptions;
        /** @var list<VersionMap> $exitVersionMaps */
        $exitVersionMaps = [];
        /** @var list<list<FormContext>> $exitFormStacks */
        $exitFormStacks = [];

        for ($i = 0; $i < $testCount; $i += 2) {
            $condition = $tests->getNode((string) $i);
            $body = $tests->getNode((string) ($i + 1));

            $condVersions = $entryVersions;
            $this->scanExpressionForMode($condition, $currentModule, $templatePath, $condVersions, $versionBindings, $priorFalseAssumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
            $branchVersions = $entryVersions;
            $branchFormStack = $entryFormStack;
            $this->invalidateInlineAssignments($condition, $branchVersions, $versionBindings);

            $branchAssumptions = $priorFalseAssumptions;
            $branchAssumptions[] = ['expr' => $condition, 'truthy' => true, 'versions' => $condVersions];

            $this->walkSequence(
                $this->flattenSequence($body),
                $currentModule,
                $templatePath,
                $branchVersions,
                $versionBindings,
                $branchAssumptions,
                $branchFormStack,
                $embeddedByIndex,
                $visitedEmbedded,
                $visitedBlocks,
                $checked,
                $problems,
            );
            $exitVersionMaps[] = $branchVersions;
            $exitFormStacks[] = $branchFormStack;

            $priorFalseAssumptions[] = ['expr' => $condition, 'truthy' => false, 'versions' => $condVersions];
            $this->invalidateInlineAssignments($condition, $entryVersions, $versionBindings);
        }

        if ($ifNode->hasNode('else')) {
            $elseVersions = $entryVersions;
            $elseFormStack = $entryFormStack;
            $this->walkSequence(
                $this->flattenSequence($ifNode->getNode('else')),
                $currentModule,
                $templatePath,
                $elseVersions,
                $versionBindings,
                $priorFalseAssumptions,
                $elseFormStack,
                $embeddedByIndex,
                $visitedEmbedded,
                $visitedBlocks,
                $checked,
                $problems,
            );
            $exitVersionMaps[] = $elseVersions;
            $exitFormStacks[] = $elseFormStack;
        } else {
            $exitVersionMaps[] = $entryVersions;
            $exitFormStacks[] = $entryFormStack;
        }

        $versions = $this->mergeBranchVersions($entryVersions, $exitVersionMaps, $versionBindings);
        $formStack = $this->mergeBranchFormStacks($entryFormStack, $exitFormStacks);
    }

    /**
     * Walk a `ForNode`, shadowing loop targets (`key_target`, `value_target`, `loop`), invalidating
     * loop-carried reassignments inside the body, and merging outer variable mutations on exit.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param array<int|string, ModuleNode> $embeddedByIndex
     * @param array<int|string, true> $visitedEmbedded
     * @param array<string, true> $visitedBlocks
     * @param list<string> $problems
     */
    private function walkForNode(
        ForNode $forNode,
        ModuleNode $currentModule,
        string $templatePath,
        array &$versions,
        array &$versionBindings,
        array $assumptions,
        array &$formStack,
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        if ($forNode->hasNode('seq')) {
            $this->scanExpressionForMode($forNode->getNode('seq'), $currentModule, $templatePath, $versions, $versionBindings, $assumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
            $this->invalidateInlineAssignments($forNode->getNode('seq'), $versions, $versionBindings);
        }

        $entryVersions = $versions;
        $entryFormStack = $formStack;
        /** @var array<string, true> $loopScoped */
        $loopScoped = ['loop' => true];
        foreach (['key_target', 'value_target'] as $targetKey) {
            if ($forNode->hasNode($targetKey)) {
                $targetName = $this->assignedVariableName($forNode->getNode($targetKey));
                if (null !== $targetName) {
                    $loopScoped[$targetName] = true;
                }
            }
        }

        $bodyNode = $forNode->getNode('body');
        $bodyVersions = $entryVersions;
        $bodyFormStack = $entryFormStack;
        foreach (array_keys($loopScoped) as $scopedName) {
            $this->assignOpaque($scopedName, $bodyVersions, $versionBindings);
        }
        // Any outer variable reassigned in the loop body can carry its mutated value into the next iteration.
        foreach ($this->collectAssignedVariableNames($bodyNode) as $assignedName) {
            if (!isset($loopScoped[$assignedName])) {
                $this->assignOpaque($assignedName, $bodyVersions, $versionBindings);
            }
        }

        $this->walkSequence(
            $this->flattenSequence($bodyNode),
            $currentModule,
            $templatePath,
            $bodyVersions,
            $versionBindings,
            $assumptions,
            $bodyFormStack,
            $embeddedByIndex,
            $visitedEmbedded,
            $visitedBlocks,
            $checked,
            $problems,
        );

        // Twig restores loop-scoped variables from `_parent` after `endfor`, while keeping outer reassignments.
        $bodyExitVersions = $bodyVersions;
        foreach (array_keys($loopScoped) as $scopedName) {
            if (isset($entryVersions[$scopedName])) {
                $bodyExitVersions[$scopedName] = $entryVersions[$scopedName];
            } else {
                unset($bodyExitVersions[$scopedName]);
            }
        }

        /** @var list<VersionMap> $exitVersionMaps */
        $exitVersionMaps = [$bodyExitVersions];
        /** @var list<list<FormContext>> $exitFormStacks */
        $exitFormStacks = [$bodyFormStack];

        if ($forNode->hasNode('else')) {
            $elseVersions = $entryVersions;
            $elseFormStack = $entryFormStack;
            foreach (array_keys($loopScoped) as $scopedName) {
                $this->assignOpaque($scopedName, $elseVersions, $versionBindings);
            }
            $this->walkSequence(
                $this->flattenSequence($forNode->getNode('else')),
                $currentModule,
                $templatePath,
                $elseVersions,
                $versionBindings,
                $assumptions,
                $elseFormStack,
                $embeddedByIndex,
                $visitedEmbedded,
                $visitedBlocks,
                $checked,
                $problems,
            );
            foreach (array_keys($loopScoped) as $scopedName) {
                if (isset($entryVersions[$scopedName])) {
                    $elseVersions[$scopedName] = $entryVersions[$scopedName];
                } else {
                    unset($elseVersions[$scopedName]);
                }
            }
            $exitVersionMaps[] = $elseVersions;
            $exitFormStacks[] = $elseFormStack;
        } else {
            $exitVersionMaps[] = $entryVersions;
            $exitFormStacks[] = $entryFormStack;
        }

        $versions = $this->mergeBranchVersions($entryVersions, $exitVersionMaps, $versionBindings);
        $formStack = $this->mergeBranchFormStacks($entryFormStack, $exitFormStacks);
    }

    /**
     * Walk a `WithNode`, binding any statically named variables into an isolated child scope without
     * leaking reassignments back out to the enclosing scope.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param array<int|string, ModuleNode> $embeddedByIndex
     * @param array<int|string, true> $visitedEmbedded
     * @param array<string, true> $visitedBlocks
     * @param list<string> $problems
     */
    private function walkWithNode(
        WithNode $withNode,
        ModuleNode $currentModule,
        string $templatePath,
        array &$versions,
        array &$versionBindings,
        array $assumptions,
        array &$formStack,
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        if (!$withNode->hasNode('body')) {
            return;
        }

        $outerVersions = $versions;
        $only = (bool) $withNode->getAttribute('only');
        $innerVersions = $only ? [] : $outerVersions;
        $innerAssumptions = $only ? [] : $assumptions;

        if ($withNode->hasNode('variables')) {
            $varsNode = $withNode->getNode('variables');
            $this->scanExpressionForMode($varsNode, $currentModule, $templatePath, $outerVersions, $versionBindings, $assumptions, [], $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
            $this->invalidateInlineAssignments($varsNode, $versions, $versionBindings);

            if ($varsNode instanceof ArrayExpression) {
                $allStaticKeys = true;
                /** @var list<array{name: string, value: Node}> $staticEntries */
                $staticEntries = [];
                foreach ($varsNode->getKeyValuePairs() as $pair) {
                    $keyNode = $pair['key'];
                    $valNode = $pair['value'];
                    if ($valNode instanceof SpreadUnary || !$keyNode instanceof ConstantExpression || !\is_string($keyNode->getAttribute('value'))) {
                        $allStaticKeys = false;
                        break;
                    }
                    $staticEntries[] = ['name' => $keyNode->getAttribute('value'), 'value' => $valNode];
                }

                if ($allStaticKeys) {
                    foreach ($staticEntries as $entry) {
                        $this->assignExpression($entry['name'], $entry['value'], $outerVersions, $innerVersions, $versionBindings);
                    }
                } else {
                    $innerVersions = [];
                    $innerAssumptions = [];
                }
            } else {
                $innerVersions = [];
                $innerAssumptions = [];
            }
        }

        $this->walkSequence(
            $this->flattenSequence($withNode->getNode('body')),
            $currentModule,
            $templatePath,
            $innerVersions,
            $versionBindings,
            $innerAssumptions,
            $formStack,
            $embeddedByIndex,
            $visitedEmbedded,
            $visitedBlocks,
            $checked,
            $problems,
        );
    }

    /**
     * Scan an evaluated Twig expression for the active walk mode (`icons` or `deps`) and follow
     * any local `block('name')` invocations with the caller's SSA variable versions.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param array<int|string, ModuleNode> $embeddedByIndex
     * @param array<int|string, true> $visitedEmbedded
     * @param array<string, true> $visitedBlocks
     * @param list<string> $problems
     */
    private function scanExpressionForMode(
        Node $expr,
        ModuleNode $currentModule,
        string $templatePath,
        array $versions,
        array &$versionBindings,
        array $assumptions,
        array $formStack,
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        if ('icons' === $this->walkMode) {
            $this->scanExpressionForIcons($expr, $templatePath, $versions, $versionBindings, $assumptions, $checked, $problems);
        } elseif ('deps' === $this->walkMode) {
            $this->scanExpressionForComponentDeps($expr, $versions, $versionBindings, $assumptions);
        }

        $this->walkLocalBlockCalls(
            $expr,
            $currentModule,
            $templatePath,
            $versions,
            $versionBindings,
            $assumptions,
            $formStack,
            $embeddedByIndex,
            $visitedEmbedded,
            $visitedBlocks,
            $checked,
            $problems,
        );
    }

    /**
     * Follow local `block('literal_name')` function invocations in the current module using the
     * caller's SSA variable bindings (guarded against recursive block cycles).
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param array<int|string, ModuleNode> $embeddedByIndex
     * @param array<int|string, true> $visitedEmbedded
     * @param array<string, true> $visitedBlocks
     * @param list<string> $problems
     */
    private function walkLocalBlockCalls(
        Node $expr,
        ModuleNode $currentModule,
        string $templatePath,
        array $versions,
        array &$versionBindings,
        array $assumptions,
        array $formStack,
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        $blocks = $currentModule->getNode('blocks');
        foreach ($this->collectLocalBlockCallNames($expr) as $blockName) {
            if (!$blocks->hasNode($blockName) || isset($this->activeBlocks[$blockName])) {
                continue;
            }
            $visitedBlocks[$blockName] = true;
            $this->activeBlocks[$blockName] = true;
            try {
                $blockVersions = $versions;
                $blockFormStack = $formStack;
                $this->walkSequence(
                    $this->flattenSequence($blocks->getNode($blockName)),
                    $currentModule,
                    $templatePath,
                    $blockVersions,
                    $versionBindings,
                    $assumptions,
                    $blockFormStack,
                    $embeddedByIndex,
                    $visitedEmbedded,
                    $visitedBlocks,
                    $checked,
                    $problems,
                );
            } finally {
                unset($this->activeBlocks[$blockName]);
            }
        }
    }

    /**
     * Collect local block names invoked via `block('literal_name')` (without a template argument).
     *
     * @return list<string>
     */
    private function collectLocalBlockCallNames(Node $node): array
    {
        /** @var array<string, true> $names */
        $names = [];
        $this->gatherLocalBlockCallNames($node, $names);

        return array_keys($names);
    }

    /**
     * @param array<string, true> $names
     */
    private function gatherLocalBlockCallNames(Node $node, array &$names): void
    {
        if ($node instanceof BlockReferenceExpression) {
            if (!$node->hasNode('template') && $node->hasNode('name')) {
                $nameArg = $node->getNode('name');
                if ($nameArg instanceof ConstantExpression && \is_string($nameArg->getAttribute('value'))) {
                    $names[$nameArg->getAttribute('value')] = true;
                }
            }
        } elseif ($node instanceof FunctionExpression && 'block' === (string) $node->getAttribute('name')) {
            $args = $node->getNode('arguments');
            $hasTemplateArg = $args->hasNode('1') || $args->hasNode('template');
            $nameArg = $args->hasNode('0')
                ? $args->getNode('0')
                : ($args->hasNode('name') ? $args->getNode('name') : null);
            if (!$hasTemplateArg && $nameArg instanceof ConstantExpression && \is_string($nameArg->getAttribute('value'))) {
                $names[$nameArg->getAttribute('value')] = true;
            }
        }

        foreach ($node as $child) {
            $this->gatherLocalBlockCallNames($child, $names);
        }
    }

    /**
     * Merge enclosing `<form>` stacks across control-flow branches: if all branches leave the same
     * stack unchanged, return it directly; otherwise retain the deepest stack and conservatively
     * union `isPostCapable` and non-POST action variants at each open form depth.
     *
     * @param list<FormContext> $entryStack
     * @param list<list<FormContext>> $exitStacks
     * @return list<FormContext>
     */
    private function mergeBranchFormStacks(array $entryStack, array $exitStacks): array
    {
        if ([] === $exitStacks) {
            return $entryStack;
        }

        $allMatchEntry = true;
        foreach ($exitStacks as $stack) {
            if ($stack !== $entryStack) {
                $allMatchEntry = false;
                break;
            }
        }
        if ($allMatchEntry) {
            return $entryStack;
        }

        $maxDepth = 0;
        foreach ($exitStacks as $stack) {
            $depth = \count($stack);
            if ($depth > $maxDepth) {
                $maxDepth = $depth;
            }
        }

        /** @var list<FormContext> $merged */
        $merged = [];
        for ($d = 0; $d < $maxDepth; ++$d) {
            $line = null;
            $isPostCapable = false;
            $allUnconditionallyOpen = true;
            /** @var list<FormActionVariant> $actionVariants */
            $actionVariants = [];
            /** @var list<FormActionVariant> $postActionVariants */
            $postActionVariants = [];
            $allHadActionProblems = true;
            $commonId = null;
            $idConsistent = true;
            $presentInAll = true;

            foreach ($exitStacks as $stack) {
                if (!isset($stack[$d])) {
                    $presentInAll = false;
                    $idConsistent = false;
                    $allUnconditionallyOpen = false;
                    $allHadActionProblems = false;
                    continue;
                }
                $ctx = $stack[$d];
                if (null === $line) {
                    $line = $ctx['line'];
                    $commonId = $ctx['id'];
                } elseif ($commonId !== $ctx['id']) {
                    $idConsistent = false;
                }
                if ($ctx['isPostCapable']) {
                    $isPostCapable = true;
                }
                if (!$ctx['unconditionallyOpen']) {
                    $allUnconditionallyOpen = false;
                }
                if (!$ctx['hasActionProblems']) {
                    $allHadActionProblems = false;
                }
                foreach ($ctx['actionVariants'] as $variant) {
                    $actionVariants[] = $variant;
                }
                foreach ($ctx['postActionVariants'] as $variant) {
                    $postActionVariants[] = $variant;
                }
            }

            if (null !== $line) {
                $merged[] = [
                    'line' => $line,
                    'isPostCapable' => $isPostCapable,
                    'unconditionallyOpen' => $presentInAll && $allUnconditionallyOpen,
                    'id' => ($presentInAll && $idConsistent) ? $commonId : null,
                    'actionVariants' => $actionVariants,
                    'postActionVariants' => $postActionVariants,
                    'hasActionProblems' => $presentInAll && $allHadActionProblems,
                ];
            }
        }

        return $merged;
    }

    /**
     * Scan a `TextNode`'s HTML content for `<form>`, `</form>`, `<button>`, and `<input>` tags
     * (which may span multiple sibling `TextNode`, `PrintNode`, and conditional Twig statements).
     *
     * @param OpenTag|null $openTag
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param list<string> $problems
     */
    private function consumeHtmlText(
        string $text,
        int $line,
        ?array &$openTag,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        array &$formStack,
        int &$checked,
        array &$problems,
    ): void {
        $len = \strlen($text);
        $offset = 0;

        while ($offset < $len) {
            if (null === $openTag) {
                if (1 !== preg_match('/<(\/form\s*>|(form|button|input)(?=[\s\/>]|$))/i', $text, $match, \PREG_OFFSET_CAPTURE, $offset)) {
                    return;
                }
                $matchStart = $match[0][1];
                $offset = $matchStart + \strlen($match[0][0]);
                if ('/' === $match[1][0][0]) {
                    if ([] !== $formStack) {
                        array_pop($formStack);
                    }
                    continue;
                }

                if (!isset($match[2])) {
                    continue;
                }
                $tagName = strtolower($match[2][0]);
                if ('form' !== $tagName && 'button' !== $tagName && 'input' !== $tagName) {
                    continue;
                }
                $lineOffset = substr_count(substr($text, 0, $matchStart), "\n");
                $openTag = [
                    'tag' => $tagName,
                    'line' => $line + $lineOffset,
                    'parts' => [],
                    'quote' => null,
                    'conditionalGroups' => [],
                ];
                continue;
            }

            $chunkStart = $offset;
            $closed = false;
            while ($offset < $len) {
                $ch = $text[$offset];
                if (null !== $openTag['quote']) {
                    if ($ch === $openTag['quote']) {
                        $openTag['quote'] = null;
                    }
                    ++$offset;
                    continue;
                }
                if ('"' === $ch || "'" === $ch) {
                    $openTag['quote'] = $ch;
                    ++$offset;
                    continue;
                }
                if ('>' === $ch) {
                    if ($offset > $chunkStart) {
                        $openTag['parts'][] = ['kind' => 'text', 'text' => substr($text, $chunkStart, $offset - $chunkStart)];
                    }
                    $this->finishOpenTag($openTag, $templatePath, $versionBindings, $assumptions, $formStack, $checked, $problems);
                    $openTag = null;
                    ++$offset;
                    $closed = true;
                    break;
                }
                ++$offset;
            }

            if (!$closed && $offset > $chunkStart) {
                $openTag['parts'][] = ['kind' => 'text', 'text' => substr($text, $chunkStart, $offset - $chunkStart)];
            }
        }
    }

    /**
     * Handle a non-text, non-print Twig statement appearing inside an open `<form>`, `<button>`,
     * or `<input>` start tag (for example `<form {% if isPost %}method="post"{% endif %} ...>` or
     * `<form method="{% if isPost %}post{% else %}get{% endif %}">`).
     *
     * @param OpenTag $openTag
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     */
    private function consumeStatementInsideOpenTag(
        Node $stmt,
        array &$openTag,
        ModuleNode $currentModule,
        array &$versions,
        array &$versionBindings,
    ): void {
        if (null !== $openTag['quote'] || $this->isInsideUnquotedAttributeValue($openTag['parts'])) {
            $openTag['parts'][] = ['kind' => 'dynamic'];
            $this->invalidateInlineAssignments($stmt, $versions, $versionBindings);

            return;
        }

        $precedingEndsMidWord = $this->partsEndMidWord($openTag['parts']);
        $branches = $this->collectInlineTagBranches($stmt, $currentModule, $versions, $versionBindings, [], $precedingEndsMidWord);

        if (!$stmt instanceof WithNode) {
            $this->invalidateInlineAssignments($stmt, $versions, $versionBindings);
        } elseif ($stmt->hasNode('variables')) {
            $this->invalidateInlineAssignments($stmt->getNode('variables'), $versions, $versionBindings);
        }

        if ($this->isConditionalGroupRelevant($openTag['tag'], $branches)) {
            $openTag['conditionalGroups'][] = $branches;
        }
    }

    /**
     * Collect the HTML attribute fragments emitted by each control-flow branch of a Twig statement
     * embedded inside an HTML start tag.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $inlineAssumptions
     * @return list<InlineBranch>
     */
    private function collectInlineTagBranches(
        Node $stmt,
        ModuleNode $currentModule,
        array $versions,
        array &$versionBindings,
        array $inlineAssumptions,
        bool $precedingEndsMidWord,
    ): array {
        if ($stmt instanceof IfNode) {
            $tests = $stmt->getNode('tests');
            $testCount = \count($tests);
            $entryVersions = $versions;
            $priorFalse = $inlineAssumptions;
            /** @var list<InlineBranch> $branches */
            $branches = [];

            for ($i = 0; $i < $testCount; $i += 2) {
                $condition = $tests->getNode((string) $i);
                $body = $tests->getNode((string) ($i + 1));

                $condVersions = $entryVersions;
                $branchVersions = $entryVersions;
                $this->invalidateInlineAssignments($condition, $branchVersions, $versionBindings);

                $branchAssumptions = $priorFalse;
                $branchAssumptions[] = ['expr' => $condition, 'truthy' => true, 'versions' => $condVersions];

                foreach ($this->collectInlineSequenceBranches(
                    $this->flattenSequence($body),
                    $currentModule,
                    $branchVersions,
                    $versionBindings,
                    $branchAssumptions,
                    $precedingEndsMidWord,
                ) as $branch) {
                    $branches[] = $branch;
                }

                $priorFalse[] = ['expr' => $condition, 'truthy' => false, 'versions' => $condVersions];
                $this->invalidateInlineAssignments($condition, $entryVersions, $versionBindings);
            }

            if ($stmt->hasNode('else')) {
                $elseVersions = $entryVersions;
                foreach ($this->collectInlineSequenceBranches(
                    $this->flattenSequence($stmt->getNode('else')),
                    $currentModule,
                    $elseVersions,
                    $versionBindings,
                    $priorFalse,
                    $precedingEndsMidWord,
                ) as $branch) {
                    $branches[] = $branch;
                }
            } else {
                $branches[] = [
                    'attributes' => [],
                    'hasDynamicAttributeName' => false,
                    'dynamicAttributeExpressions' => [],
                    'assumptions' => $priorFalse,
                ];
            }

            return $branches;
        }

        if ($stmt instanceof ForNode) {
            $bodyVersions = $versions;
            if ($stmt->hasNode('seq')) {
                $this->invalidateInlineAssignments($stmt->getNode('seq'), $bodyVersions, $versionBindings);
            }
            $this->assignOpaque('loop', $bodyVersions, $versionBindings);
            foreach (['key_target', 'value_target'] as $targetKey) {
                if ($stmt->hasNode($targetKey)) {
                    $targetName = $this->assignedVariableName($stmt->getNode($targetKey));
                    if (null !== $targetName) {
                        $this->assignOpaque($targetName, $bodyVersions, $versionBindings);
                    }
                }
            }
            $bodyNode = $stmt->getNode('body');
            foreach ($this->collectAssignedVariableNames($bodyNode) as $assignedName) {
                $this->assignOpaque($assignedName, $bodyVersions, $versionBindings);
            }

            $branches = $this->collectInlineSequenceBranches(
                $this->flattenSequence($bodyNode),
                $currentModule,
                $bodyVersions,
                $versionBindings,
                $inlineAssumptions,
                $precedingEndsMidWord,
            );
            if ($stmt->hasNode('else')) {
                $elseVersions = $versions;
                foreach ($this->collectInlineSequenceBranches(
                    $this->flattenSequence($stmt->getNode('else')),
                    $currentModule,
                    $elseVersions,
                    $versionBindings,
                    $inlineAssumptions,
                    $precedingEndsMidWord,
                ) as $branch) {
                    $branches[] = $branch;
                }
            } else {
                $branches[] = [
                    'attributes' => [],
                    'hasDynamicAttributeName' => false,
                    'dynamicAttributeExpressions' => [],
                    'assumptions' => $inlineAssumptions,
                ];
            }

            return $branches;
        }

        if ($stmt instanceof AutoEscapeNode || $stmt instanceof CaptureNode) {
            if ($stmt->hasNode('body')) {
                return $this->collectInlineSequenceBranches(
                    $this->flattenSequence($stmt->getNode('body')),
                    $currentModule,
                    $versions,
                    $versionBindings,
                    $inlineAssumptions,
                    $precedingEndsMidWord,
                );
            }

            return [[
                'attributes' => [],
                'hasDynamicAttributeName' => false,
                'dynamicAttributeExpressions' => [],
                'assumptions' => $inlineAssumptions,
            ]];
        }

        if ($stmt instanceof WithNode && $stmt->hasNode('body')) {
            $only = (bool) $stmt->getAttribute('only');
            $innerVersions = $only ? [] : $versions;
            $innerAssumptions = $only ? [] : $inlineAssumptions;
            if ($stmt->hasNode('variables')) {
                $varsNode = $stmt->getNode('variables');
                if ($varsNode instanceof ArrayExpression) {
                    $allStaticKeys = true;
                    /** @var list<array{name: string, value: Node}> $staticEntries */
                    $staticEntries = [];
                    foreach ($varsNode->getKeyValuePairs() as $pair) {
                        $keyNode = $pair['key'];
                        $valNode = $pair['value'];
                        if ($valNode instanceof SpreadUnary || !$keyNode instanceof ConstantExpression || !\is_string($keyNode->getAttribute('value'))) {
                            $allStaticKeys = false;
                            break;
                        }
                        $staticEntries[] = ['name' => $keyNode->getAttribute('value'), 'value' => $valNode];
                    }
                    if ($allStaticKeys) {
                        foreach ($staticEntries as $entry) {
                            $this->assignExpression($entry['name'], $entry['value'], $versions, $innerVersions, $versionBindings);
                        }
                    } else {
                        $innerVersions = [];
                        $innerAssumptions = [];
                    }
                } else {
                    $innerVersions = [];
                    $innerAssumptions = [];
                }
            }

            return $this->collectInlineSequenceBranches(
                $this->flattenSequence($stmt->getNode('body')),
                $currentModule,
                $innerVersions,
                $versionBindings,
                $innerAssumptions,
                $precedingEndsMidWord,
            );
        }

        if ($stmt instanceof BlockReferenceNode) {
            $blockName = (string) $stmt->getAttribute('name');
            $blocks = $currentModule->getNode('blocks');
            if ($blocks->hasNode($blockName)) {
                return $this->collectInlineSequenceBranches(
                    $this->flattenSequence($blocks->getNode($blockName)),
                    $currentModule,
                    $versions,
                    $versionBindings,
                    $inlineAssumptions,
                    $precedingEndsMidWord,
                );
            }
        }

        // Fail closed for any opaque statement inside a start tag (e.g. include/component/macro call).
        return [[
            'attributes' => [],
            'hasDynamicAttributeName' => true,
            'dynamicAttributeExpressions' => [],
            'assumptions' => $inlineAssumptions,
        ]];
    }

    /**
     * Collect inline HTML attributes from a sequence of statements inside a Twig branch embedded in
     * an HTML start tag.
     *
     * @param list<Node> $statements
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $inlineAssumptions
     * @return list<InlineBranch>
     */
    private function collectInlineSequenceBranches(
        array $statements,
        ModuleNode $currentModule,
        array $versions,
        array &$versionBindings,
        array $inlineAssumptions,
        bool $precedingEndsMidWord,
    ): array {
        /** @var list<TagPart> $parts */
        $parts = [];
        /** @var list<list<InlineBranch>> $nestedGroups */
        $nestedGroups = [];
        /** @var ?string $quote */
        $quote = null;
        $firstTokenChecked = false;
        $startsMidWord = false;

        foreach ($statements as $stmt) {
            if ($stmt instanceof TextNode) {
                $data = (string) $stmt->getAttribute('data');
                if (!$firstTokenChecked && '' !== $data) {
                    $firstTokenChecked = true;
                    if ($precedingEndsMidWord && !ctype_space($data[0])) {
                        $startsMidWord = true;
                    }
                }
                $len = \strlen($data);
                $chunkStart = 0;
                for ($i = 0; $i < $len; ++$i) {
                    $ch = $data[$i];
                    if (null !== $quote) {
                        if ($ch === $quote) {
                            $quote = null;
                        }
                        continue;
                    }
                    if ('"' === $ch || "'" === $ch) {
                        $quote = $ch;
                        continue;
                    }
                    if ('>' === $ch) {
                        if ($i > $chunkStart) {
                            $parts[] = ['kind' => 'text', 'text' => substr($data, $chunkStart, $i - $chunkStart)];
                        }
                        $chunkStart = $len;
                        break;
                    }
                }
                if ($chunkStart < $len) {
                    $parts[] = ['kind' => 'text', 'text' => substr($data, $chunkStart)];
                }
                continue;
            }

            if ($stmt instanceof PrintNode) {
                $firstTokenChecked = true;
                $parts[] = [
                    'kind' => 'expr',
                    'node' => $this->unwrapAutoEscape($stmt->getNode('expr')),
                    'versions' => $versions,
                ];
                $this->invalidateInlineAssignments($stmt->getNode('expr'), $versions, $versionBindings);
                continue;
            }

            if ($stmt instanceof DoNode) {
                $this->invalidateInlineAssignments($stmt->getNode('expr'), $versions, $versionBindings);
                continue;
            }

            if ($stmt instanceof SetNode) {
                $assignedNames = $this->setNodeAssignedNames($stmt);
                if ((bool) $stmt->getAttribute('capture')) {
                    foreach ($assignedNames as $varName) {
                        $this->assignOpaque($varName, $versions, $versionBindings);
                    }
                } else {
                    $rhsVersions = $versions;
                    $rawValues = $stmt->getNode('values');
                    /** @var list<Node> $values */
                    $values = [];
                    if ($rawValues::class === Nodes::class) {
                        foreach ($rawValues as $valueNode) {
                            $values[] = $valueNode;
                        }
                    } else {
                        $values[] = $rawValues;
                    }
                    foreach ($values as $valueNode) {
                        $this->invalidateInlineAssignments($valueNode, $versions, $versionBindings);
                    }
                    foreach ($assignedNames as $idx => $varName) {
                        if (isset($values[$idx])) {
                            $this->assignExpression($varName, $values[$idx], $rhsVersions, $versions, $versionBindings);
                        } else {
                            $this->assignOpaque($varName, $versions, $versionBindings);
                        }
                    }
                }
                continue;
            }

            if (null !== $quote || $this->isInsideUnquotedAttributeValue($parts)) {
                $parts[] = ['kind' => 'dynamic'];
                $this->invalidateInlineAssignments($stmt, $versions, $versionBindings);
                continue;
            }

            $nestedBranches = $this->collectInlineTagBranches(
                $stmt,
                $currentModule,
                $versions,
                $versionBindings,
                [],
                $this->partsEndMidWord($parts),
            );
            $nestedGroups[] = $nestedBranches;
            if (!$stmt instanceof WithNode) {
                $this->invalidateInlineAssignments($stmt, $versions, $versionBindings);
            }
        }

        $parsed = $this->parseHtmlAttributes($parts);
        /** @var InlineBranch $baseBranch */
        $baseBranch = [
            'attributes' => $parsed['attributes'],
            'hasDynamicAttributeName' => $parsed['hasDynamicAttributeName'] || $startsMidWord,
            'dynamicAttributeExpressions' => $parsed['dynamicAttributeExpressions'],
            'assumptions' => $inlineAssumptions,
        ];

        return $this->expandConditionalCombinations($baseBranch, $nestedGroups);
    }

    /**
     * @param 'form'|'button'|'input' $tag
     * @param list<InlineBranch> $branches
     */
    private function isConditionalGroupRelevant(string $tag, array $branches): bool
    {
        foreach ($branches as $branch) {
            if ('form' === $tag) {
                if (isset($branch['attributes']['method']) || isset($branch['attributes']['action']) || $branch['hasDynamicAttributeName']) {
                    return true;
                }
            } else {
                if (
                    isset($branch['attributes']['formmethod'])
                    || isset($branch['attributes']['formaction'])
                    || $this->expressionsMentionAttribute($branch['dynamicAttributeExpressions'], 'formmethod')
                    || $this->expressionsMentionAttribute($branch['dynamicAttributeExpressions'], 'formaction')
                ) {
                    return true;
                }
            }
        }

        return false;
    }

    /**
     * Expand relevant conditional attribute groups into concrete attribute combinations (capped at
     * 16 combinations; falls back to a fail-closed conservative merge if exceeded).
     *
     * @param InlineBranch $base
     * @param list<list<InlineBranch>> $groups
     * @return list<InlineBranch>
     */
    private function expandConditionalCombinations(array $base, array $groups): array
    {
        $combinations = [$base];

        foreach ($groups as $group) {
            if ([] === $group) {
                continue;
            }

            if (\count($combinations) * \count($group) <= 16) {
                /** @var list<InlineBranch> $next */
                $next = [];
                foreach ($combinations as $existing) {
                    foreach ($group as $branch) {
                        $next[] = $this->mergeInlineBranches($existing, $branch);
                    }
                }
                $combinations = $next;
                continue;
            }

            // Fail-closed fallback when many sequential conditionals appear in a single start tag:
            // union method/formmethod/dynamic attributes across branches without assuming any
            // conditionally emitted action/formaction is unconditionally present.
            /** @var array<string, list<list<TagPart>>> $unionAttrs */
            $unionAttrs = [];
            $anyDynamic = false;
            /** @var list<Node> $unionExprs */
            $unionExprs = [];
            foreach ($group as $branch) {
                if ($branch['hasDynamicAttributeName']) {
                    $anyDynamic = true;
                }
                foreach ($branch['dynamicAttributeExpressions'] as $expr) {
                    $unionExprs[] = $expr;
                }
                foreach (['method', 'formmethod', 'formaction'] as $key) {
                    if (isset($branch['attributes'][$key])) {
                        foreach ($branch['attributes'][$key] as $occ) {
                            $unionAttrs[$key][] = $occ;
                        }
                    }
                }
            }
            $conservativeBranch = [
                'attributes' => $unionAttrs,
                'hasDynamicAttributeName' => $anyDynamic,
                'dynamicAttributeExpressions' => $unionExprs,
                'assumptions' => [],
            ];
            $next = [];
            foreach ($combinations as $existing) {
                $next[] = $this->mergeInlineBranches($existing, $conservativeBranch);
            }
            $combinations = $next;
        }

        return $combinations;
    }

    /**
     * @param InlineBranch $left
     * @param InlineBranch $right
     * @return InlineBranch
     */
    private function mergeInlineBranches(array $left, array $right): array
    {
        $attributes = $left['attributes'];
        foreach ($right['attributes'] as $name => $occurrences) {
            foreach ($occurrences as $occ) {
                $attributes[$name][] = $occ;
            }
        }

        return [
            'attributes' => $attributes,
            'hasDynamicAttributeName' => $left['hasDynamicAttributeName'] || $right['hasDynamicAttributeName'],
            'dynamicAttributeExpressions' => array_merge($left['dynamicAttributeExpressions'], $right['dynamicAttributeExpressions']),
            'assumptions' => array_merge($left['assumptions'], $right['assumptions']),
        ];
    }

    /**
     * Finalize a closed `<form>`, `<button>`, or `<input>` start tag.
     *
     * @param OpenTag $openTag
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param list<string> $problems
     */
    private function finishOpenTag(
        array $openTag,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        array &$formStack,
        int &$checked,
        array &$problems,
    ): void {
        $base = $this->parseHtmlAttributes($openTag['parts']);
        /** @var InlineBranch $baseBranch */
        $baseBranch = [
            'attributes' => $base['attributes'],
            'hasDynamicAttributeName' => $base['hasDynamicAttributeName'],
            'dynamicAttributeExpressions' => $base['dynamicAttributeExpressions'],
            'assumptions' => [],
        ];
        $combinations = $this->expandConditionalCombinations($baseBranch, $openTag['conditionalGroups']);

        if ('form' === $openTag['tag']) {
            $this->validateFormCombinations($combinations, $base['attributes'], $openTag['line'], $templatePath, $versionBindings, $assumptions, $formStack, $checked, $problems);

            return;
        }

        $this->validateSubmitControlCombinations($openTag['tag'], $combinations, $openTag['line'], $templatePath, $versionBindings, $assumptions, $formStack, $checked, $problems);
        if ('input' === $openTag['tag']) {
            $this->validateCsrfInputCombinations($combinations, $openTag['line'], $templatePath, $versionBindings, $assumptions, $formStack, $problems);
        }
    }

    /**
     * @param list<InlineBranch> $combinations
     * @param array<string, list<list<TagPart>>> $baseAttributes
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param list<string> $problems
     */
    private function validateFormCombinations(
        array $combinations,
        array $baseAttributes,
        int $line,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        array &$formStack,
        int &$checked,
        array &$problems,
    ): void {
        $anyPostCapable = false;
        $formChecked = false;
        /** @var list<FormActionVariant> $nonPostActionVariants */
        $nonPostActionVariants = [];
        /** @var list<FormActionVariant> $postActionVariants */
        $postActionVariants = [];
        /** @var array<string, true> $seenProblems */
        $seenProblems = [];

        foreach ($combinations as $combo) {
            $isPostCapable = $this->isFormCombinationPostCapable($combo);
            if ($isPostCapable) {
                $anyPostCapable = true;
                $postActionVariants[] = [
                    'actions' => $combo['attributes']['action'] ?? [],
                    'inlineAssumptions' => $combo['assumptions'],
                ];
                if (!$formChecked) {
                    ++$checked;
                    $formChecked = true;
                }
                $comboAssumptions = array_merge($assumptions, $combo['assumptions']);
                /** @var list<string> $comboProblems */
                $comboProblems = [];
                $this->validatePostActions(
                    $combo['attributes']['action'] ?? [],
                    $line,
                    'POST <form>',
                    'action',
                    $templatePath,
                    $versionBindings,
                    $comboAssumptions,
                    $comboProblems,
                );
                foreach ($comboProblems as $problem) {
                    if (!isset($seenProblems[$problem])) {
                        $seenProblems[$problem] = true;
                        $problems[] = $problem;
                    }
                }
            } else {
                $nonPostActionVariants[] = [
                    'actions' => $combo['attributes']['action'] ?? [],
                    'inlineAssumptions' => $combo['assumptions'],
                ];
            }
        }

        $staticId = null;
        if (isset($baseAttributes['id']) && 1 === \count($baseAttributes['id'])) {
            $rawId = $this->staticAttributeValue($baseAttributes['id'][0]);
            if (null !== $rawId) {
                $decodedId = trim(html_entity_decode($rawId, \ENT_QUOTES | \ENT_HTML5, 'UTF-8'));
                if ('' !== $decodedId) {
                    $staticId = $decodedId;
                }
            }
        }

        $formStack[] = [
            'line' => $line,
            'isPostCapable' => $anyPostCapable,
            'unconditionallyOpen' => true,
            'id' => $staticId,
            'actionVariants' => $nonPostActionVariants,
            'postActionVariants' => $postActionVariants,
            'hasActionProblems' => [] !== $seenProblems,
        ];
    }

    /**
     * @param 'button'|'input' $tagName
     * @param list<InlineBranch> $combinations
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param list<string> $problems
     */
    private function validateSubmitControlCombinations(
        string $tagName,
        array $combinations,
        int $line,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        array $formStack,
        int &$checked,
        array &$problems,
    ): void {
        $enclosingForm = [] !== $formStack ? $formStack[\count($formStack) - 1] : null;
        $controlChecked = false;
        /** @var array<string, true> $seenProblems */
        $seenProblems = [];

        $recordProblem = static function (string $problem) use (&$seenProblems, &$problems): void {
            if (!isset($seenProblems[$problem])) {
                $seenProblems[$problem] = true;
                $problems[] = $problem;
            }
        };

        foreach ($combinations as $combo) {
            $comboAssumptions = array_merge($assumptions, $combo['assumptions']);
            $formMethodOccurrences = $combo['attributes']['formmethod'] ?? [];
            $formActionOccurrences = $combo['attributes']['formaction'] ?? [];
            $hasDynamicFormMethodExpr = $this->expressionsMentionAttribute($combo['dynamicAttributeExpressions'], 'formmethod');
            $hasDynamicFormActionExpr = $this->expressionsMentionAttribute($combo['dynamicAttributeExpressions'], 'formaction');

            $hasFormMethod = [] !== $formMethodOccurrences || $hasDynamicFormMethodExpr;
            $formMethodIsPostCapable = $hasDynamicFormMethodExpr || $this->anyMethodOccurrencePostCapable($formMethodOccurrences);
            $hasFormAction = [] !== $formActionOccurrences || $hasDynamicFormActionExpr;

            if ($hasFormAction) {
                $submitsPost = $formMethodIsPostCapable || (!$hasFormMethod && null !== $enclosingForm && $enclosingForm['isPostCapable']);
                if (!$submitsPost) {
                    continue;
                }

                if (!$controlChecked) {
                    ++$checked;
                    $controlChecked = true;
                }

                if ($hasDynamicFormActionExpr && [] === $formActionOccurrences) {
                    $recordProblem(\sprintf(
                        '%s:%d: POST-capable <%s> must bind formaction to a single Twig expression validated with uxor_safe_url(\'same_origin\', null) or a literal path(...) route',
                        $templatePath,
                        $line,
                        $tagName,
                    ));
                    continue;
                }

                /** @var list<string> $comboProblems */
                $comboProblems = [];
                $this->validatePostActions(
                    $formActionOccurrences,
                    $line,
                    \sprintf('POST <%s>', $tagName),
                    'formaction',
                    $templatePath,
                    $versionBindings,
                    $comboAssumptions,
                    $comboProblems,
                );
                foreach ($comboProblems as $problem) {
                    $recordProblem($problem);
                }
                continue;
            }

            if (!$formMethodIsPostCapable) {
                continue;
            }

            if (!$controlChecked) {
                ++$checked;
                $controlChecked = true;
            }

            if (null === $enclosingForm) {
                $recordProblem(\sprintf(
                    '%s:%d: <%s> with POST-capable formmethod without formaction must sit inside a provably safe <form>',
                    $templatePath,
                    $line,
                    $tagName,
                ));
                continue;
            }

            if (isset($combo['attributes']['form'])) {
                $matchesEnclosing = false;
                if (null !== $enclosingForm['id'] && 1 === \count($combo['attributes']['form'])) {
                    $rawTarget = $this->staticAttributeValue($combo['attributes']['form'][0]);
                    if (null !== $rawTarget && trim(html_entity_decode($rawTarget, \ENT_QUOTES | \ENT_HTML5, 'UTF-8')) === $enclosingForm['id']) {
                        $matchesEnclosing = true;
                    }
                }
                if (!$matchesEnclosing) {
                    $recordProblem(\sprintf(
                        '%s:%d: <%s> with POST-capable formmethod and external form target must bind a validated formaction',
                        $templatePath,
                        $line,
                        $tagName,
                    ));
                    continue;
                }
            }

            foreach ($enclosingForm['actionVariants'] as $variant) {
                $variantAssumptions = array_merge($comboAssumptions, $variant['inlineAssumptions']);
                /** @var list<string> $comboProblems */
                $comboProblems = [];
                $this->validatePostActions(
                    $variant['actions'],
                    $line,
                    \sprintf('<%s> with POST-capable formmethod (enclosing <form> at line %d)', $tagName, $enclosingForm['line']),
                    'action',
                    $templatePath,
                    $versionBindings,
                    $variantAssumptions,
                    $comboProblems,
                );
                foreach ($comboProblems as $problem) {
                    $recordProblem($problem);
                }
            }
        }
    }

    /**
     * @param InlineBranch $combo
     */
    private function isFormCombinationPostCapable(array $combo): bool
    {
        if ($combo['hasDynamicAttributeName']) {
            return true;
        }

        if (!isset($combo['attributes']['method'])) {
            return false;
        }

        return $this->anyMethodOccurrencePostCapable($combo['attributes']['method']);
    }

    /**
     * @param list<list<TagPart>> $occurrences
     */
    private function anyMethodOccurrencePostCapable(array $occurrences): bool
    {
        foreach ($occurrences as $parts) {
            if (!$this->isProvablyNonPostMethod($parts)) {
                return true;
            }
        }

        return false;
    }

    /**
     * Returns true ONLY when a `method` or `formmethod` attribute value is statically provable
     * (after HTML5 entity decoding) to be `get` or `dialog`.
     *
     * @param list<TagPart> $parts
     */
    private function isProvablyNonPostMethod(array $parts): bool
    {
        $static = $this->staticAttributeValue($parts);
        if (null === $static) {
            return false;
        }

        $decoded = strtolower(trim(html_entity_decode($static, \ENT_QUOTES | \ENT_HTML5, 'UTF-8')));

        return 'get' === $decoded || 'dialog' === $decoded;
    }

    /**
     * @param list<list<TagPart>> $actionOccurrences
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     */
    private function validatePostActions(
        array $actionOccurrences,
        int $line,
        string $subject,
        string $attrName,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        array &$problems,
    ): void {
        if ([] === $actionOccurrences) {
            $problems[] = \sprintf('%s:%d: %s is missing an %s attribute', $templatePath, $line, $subject, $attrName);

            return;
        }

        foreach ($actionOccurrences as $actionParts) {
            $this->validateSinglePostAction($actionParts, $line, $subject, $attrName, $templatePath, $versionBindings, $assumptions, $problems);
        }
    }

    /**
     * @param list<TagPart> $actionParts
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     */
    private function validateSinglePostAction(
        array $actionParts,
        int $line,
        string $subject,
        string $attrName,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        array &$problems,
    ): void {
        $actionTokens = $this->trimStaticWhitespaceTokens($actionParts);
        if (1 !== \count($actionTokens) || 'expr' !== $actionTokens[0]['kind']) {
            $problems[] = \sprintf(
                '%s:%d: %s must bind %s to a single Twig expression validated with uxor_safe_url(\'same_origin\', null) or a literal path(...) route',
                $templatePath,
                $line,
                $subject,
                $attrName,
            );

            return;
        }

        $actionExpr = $actionTokens[0]['node'];
        $actionVersions = $actionTokens[0]['versions'];
        if ($this->isLiteralPathCall($actionExpr)) {
            return;
        }

        if (!$this->isSameOriginSanitized($actionExpr, $actionVersions, $versionBindings)) {
            $problems[] = \sprintf(
                '%s:%d: %s %s must be sanitized with uxor_safe_url(\'same_origin\', null) or be a literal path(...) route',
                $templatePath,
                $line,
                $subject,
                $attrName,
            );

            return;
        }

        $varName = $this->variableName($actionExpr);
        if (null !== $varName) {
            $targetCanonicalKey = $this->canonicalVarKey($this->varKey($varName, $actionVersions), $versionBindings);
            if (!$this->isVariableGuarded($targetCanonicalKey, $assumptions, $versionBindings)) {
                $problems[] = \sprintf(
                    '%s:%d: %s %s="{{ %s }}" must sit inside an enclosing Twig IfNode branch that proves "%s" is non-null (not unconditional, not in a falsy else branch, and not after endif)',
                    $templatePath,
                    $line,
                    $subject,
                    $attrName,
                    $varName,
                    $varName,
                );
            }

            return;
        }

        // Inline `{{ expr|uxor_safe_url('same_origin', null) }}` without a named variable:
        // still requires an enclosing IfNode proving the exact sanitized expression is non-null.
        if (!$this->isExpressionGuarded($actionExpr, $actionVersions, $assumptions, $versionBindings)) {
            $problems[] = \sprintf(
                '%s:%d: %s with an inline uxor_safe_url(\'same_origin\', null) %s must sit inside an enclosing Twig IfNode branch proving the sanitized %s is non-null',
                $templatePath,
                $line,
                $subject,
                $attrName,
                $attrName,
            );
        }
    }

    /**
     * Parse HTML attributes from a sequence of text chunks, Twig PrintNode expressions, and dynamic
     * placeholders, preserving all duplicate occurrences and recording dynamic attribute-name items.
     *
     * @param list<TagPart> $parts
     * @return ParsedAttributes
     */
    private function parseHtmlAttributes(array $parts): array
    {
        // Flatten into a cursor over atomic items: single characters for text, expr nodes, or dynamic markers.
        /** @var list<array{kind: 'char', ch: string}|array{kind: 'expr', node: Node, versions: VersionMap}|array{kind: 'dynamic'}> $stream */
        $stream = [];
        foreach ($parts as $part) {
            if ('expr' === $part['kind']) {
                $stream[] = ['kind' => 'expr', 'node' => $part['node'], 'versions' => $part['versions']];
                continue;
            }
            if ('dynamic' === $part['kind']) {
                $stream[] = ['kind' => 'dynamic'];
                continue;
            }
            $len = \strlen($part['text']);
            for ($k = 0; $k < $len; ++$k) {
                $stream[] = ['kind' => 'char', 'ch' => $part['text'][$k]];
            }
        }

        /** @var array<string, list<list<TagPart>>> $attributes */
        $attributes = [];
        $hasDynamicAttributeName = false;
        /** @var list<Node> $dynamicAttributeExpressions */
        $dynamicAttributeExpressions = [];
        $n = \count($stream);
        $i = 0;

        $isSpace = static fn (array $item): bool => 'char' === $item['kind'] && ctype_space($item['ch']);

        while ($i < $n) {
            while ($i < $n && ($isSpace($stream[$i]) || ('char' === $stream[$i]['kind'] && '/' === $stream[$i]['ch']))) {
                ++$i;
            }
            if ($i >= $n) {
                break;
            }

            if ('expr' === $stream[$i]['kind']) {
                $hasDynamicAttributeName = true;
                $dynamicAttributeExpressions[] = $stream[$i]['node'];
                ++$i;
                continue;
            }

            if ('dynamic' === $stream[$i]['kind']) {
                $hasDynamicAttributeName = true;
                ++$i;
                continue;
            }

            // Read attribute name.
            $name = '';
            $nameInterruptedByDynamic = false;
            while ($i < $n) {
                if ('expr' === $stream[$i]['kind']) {
                    $hasDynamicAttributeName = true;
                    $dynamicAttributeExpressions[] = $stream[$i]['node'];
                    $nameInterruptedByDynamic = true;
                    ++$i;
                    continue;
                }
                if ('dynamic' === $stream[$i]['kind']) {
                    $hasDynamicAttributeName = true;
                    $nameInterruptedByDynamic = true;
                    ++$i;
                    continue;
                }
                if (ctype_space($stream[$i]['ch']) || '=' === $stream[$i]['ch'] || '/' === $stream[$i]['ch']) {
                    break;
                }
                $name .= $stream[$i]['ch'];
                ++$i;
            }
            if ('' === $name && !$nameInterruptedByDynamic) {
                ++$i;
                continue;
            }
            $attrName = strtolower($name);

            while ($i < $n && $isSpace($stream[$i])) {
                ++$i;
            }

            if ($i >= $n || 'char' !== $stream[$i]['kind'] || '=' !== $stream[$i]['ch']) {
                if (!$nameInterruptedByDynamic) {
                    $attributes[$attrName][] = [];
                }
                continue;
            }
            ++$i; // consume '='

            while ($i < $n && $isSpace($stream[$i])) {
                ++$i;
            }
            if ($i >= $n) {
                if (!$nameInterruptedByDynamic) {
                    $attributes[$attrName][] = [];
                }
                break;
            }

            /** @var list<TagPart> $valueParts */
            $valueParts = [];
            $textBuf = '';

            if ('char' === $stream[$i]['kind'] && ('"' === $stream[$i]['ch'] || "'" === $stream[$i]['ch'])) {
                $quote = $stream[$i]['ch'];
                ++$i;
                while ($i < $n) {
                    if ('char' === $stream[$i]['kind'] && $stream[$i]['ch'] === $quote) {
                        ++$i;
                        break;
                    }
                    if ('expr' === $stream[$i]['kind']) {
                        if ('' !== $textBuf) {
                            $valueParts[] = ['kind' => 'text', 'text' => $textBuf];
                            $textBuf = '';
                        }
                        $valueParts[] = ['kind' => 'expr', 'node' => $stream[$i]['node'], 'versions' => $stream[$i]['versions']];
                    } elseif ('dynamic' === $stream[$i]['kind']) {
                        if ('' !== $textBuf) {
                            $valueParts[] = ['kind' => 'text', 'text' => $textBuf];
                            $textBuf = '';
                        }
                        $valueParts[] = ['kind' => 'dynamic'];
                    } else {
                        $textBuf .= $stream[$i]['ch'];
                    }
                    ++$i;
                }
            } else {
                while ($i < $n && !$isSpace($stream[$i])) {
                    if ('char' === $stream[$i]['kind'] && '/' === $stream[$i]['ch'] && $i + 1 === $n) {
                        ++$i;
                        break;
                    }
                    if ('expr' === $stream[$i]['kind']) {
                        if ('' !== $textBuf) {
                            $valueParts[] = ['kind' => 'text', 'text' => $textBuf];
                            $textBuf = '';
                        }
                        $valueParts[] = ['kind' => 'expr', 'node' => $stream[$i]['node'], 'versions' => $stream[$i]['versions']];
                    } elseif ('dynamic' === $stream[$i]['kind']) {
                        if ('' !== $textBuf) {
                            $valueParts[] = ['kind' => 'text', 'text' => $textBuf];
                            $textBuf = '';
                        }
                        $valueParts[] = ['kind' => 'dynamic'];
                    } else {
                        $textBuf .= $stream[$i]['ch'];
                    }
                    ++$i;
                }
            }

            if ('' !== $textBuf) {
                $valueParts[] = ['kind' => 'text', 'text' => $textBuf];
            }
            if (!$nameInterruptedByDynamic) {
                $attributes[$attrName][] = $valueParts;
            }
        }

        return [
            'attributes' => $attributes,
            'hasDynamicAttributeName' => $hasDynamicAttributeName,
            'dynamicAttributeExpressions' => $dynamicAttributeExpressions,
        ];
    }

    /**
     * Check whether the collected start-tag parts currently end immediately after `=` (or partway
     * through an unquoted attribute value) so a subsequent Twig statement emits part of that value.
     *
     * @param list<TagPart> $parts
     */
    private function isInsideUnquotedAttributeValue(array $parts): bool
    {
        $state = 'before_name'; // before_name | name | after_name | after_eq | unquoted_value | quoted_value
        $quote = '';

        foreach ($parts as $part) {
            if ('text' !== $part['kind']) {
                if ('after_eq' === $state || 'unquoted_value' === $state) {
                    $state = 'unquoted_value';
                } elseif ('quoted_value' !== $state) {
                    $state = 'before_name';
                }
                continue;
            }

            $text = $part['text'];
            $len = \strlen($text);
            for ($i = 0; $i < $len; ++$i) {
                $ch = $text[$i];
                if ('quoted_value' === $state) {
                    if ($ch === $quote) {
                        $state = 'before_name';
                    }
                    continue;
                }
                if ('before_name' === $state) {
                    if (!ctype_space($ch) && '/' !== $ch && '=' !== $ch) {
                        $state = 'name';
                    }
                    continue;
                }
                if ('name' === $state) {
                    if ('=' === $ch) {
                        $state = 'after_eq';
                    } elseif (ctype_space($ch)) {
                        $state = 'after_name';
                    } elseif ('/' === $ch) {
                        $state = 'before_name';
                    }
                    continue;
                }
                if ('after_name' === $state) {
                    if ('=' === $ch) {
                        $state = 'after_eq';
                    } elseif (!ctype_space($ch) && '/' !== $ch) {
                        $state = 'name';
                    }
                    continue;
                }
                if ('after_eq' === $state) {
                    if (ctype_space($ch)) {
                        continue;
                    }
                    if ('"' === $ch || "'" === $ch) {
                        $quote = $ch;
                        $state = 'quoted_value';
                    } else {
                        $state = 'unquoted_value';
                    }
                    continue;
                }
                if ('unquoted_value' === $state) {
                    if (ctype_space($ch)) {
                        $state = 'before_name';
                    }
                }
            }
        }

        return 'after_eq' === $state || 'unquoted_value' === $state;
    }

    /**
     * @param list<TagPart> $parts
     */
    private function partsEndMidWord(array $parts): bool
    {
        if ([] === $parts) {
            return false;
        }

        $last = $parts[\count($parts) - 1];
        if ('text' !== $last['kind'] || '' === $last['text']) {
            return false;
        }

        $ch = $last['text'][\strlen($last['text']) - 1];

        return !ctype_space($ch) && '"' !== $ch && "'" !== $ch && '/' !== $ch;
    }

    /**
     * @param list<Node> $expressions
     */
    private function expressionsMentionAttribute(array $expressions, string $attributeName): bool
    {
        $pattern = '/\b'.preg_quote($attributeName, '/').'\b/i';
        foreach ($expressions as $expr) {
            if ($this->nodeMentionsAttributePattern($expr, $pattern)) {
                return true;
            }
        }

        return false;
    }

    private function nodeMentionsAttributePattern(Node $node, string $pattern): bool
    {
        if ($node instanceof ConstantExpression && \is_string($node->getAttribute('value'))) {
            $decoded = html_entity_decode($node->getAttribute('value'), \ENT_QUOTES | \ENT_HTML5, 'UTF-8');
            if (1 === preg_match($pattern, $decoded)) {
                return true;
            }
        }

        foreach ($node as $child) {
            if ($this->nodeMentionsAttributePattern($child, $pattern)) {
                return true;
            }
        }

        return false;
    }

    /**
     * @param list<TagPart>|null $parts
     */
    private function staticAttributeValue(?array $parts): ?string
    {
        if (null === $parts || [] === $parts) {
            return null;
        }

        $out = '';
        foreach ($parts as $part) {
            if ('text' !== $part['kind']) {
                return null;
            }
            $out .= $part['text'];
        }

        return $out;
    }

    /**
     * @param list<TagPart> $parts
     * @return list<TagPart>
     */
    private function trimStaticWhitespaceTokens(array $parts): array
    {
        $filtered = [];
        foreach ($parts as $part) {
            if ('text' === $part['kind'] && '' === trim($part['text'])) {
                continue;
            }
            $filtered[] = $part;
        }

        return $filtered;
    }

    private function unwrapAutoEscape(Node $expr): Node
    {
        while ($expr instanceof EscapeFilter) {
            $expr = $expr->getNode('node');
        }

        return $expr;
    }

    private function filterName(FilterExpression $node): string
    {
        if ($node->hasAttribute('name')) {
            return (string) $node->getAttribute('name');
        }

        if ($node->hasNode('filter') && $node->getNode('filter')->hasAttribute('value')) {
            return (string) $node->getNode('filter')->getAttribute('value');
        }

        return '';
    }

    private function variableName(Node $node): ?string
    {
        $node = $this->unwrapAutoEscape($node);
        if ($node instanceof ContextVariable || $node instanceof NameExpression) {
            return (string) $node->getAttribute('name');
        }

        return null;
    }

    private function isLiteralPathCall(Node $expr): bool
    {
        $expr = $this->unwrapAutoEscape($expr);
        if (!$expr instanceof FunctionExpression || 'path' !== (string) $expr->getAttribute('name')) {
            return false;
        }

        $args = $expr->getNode('arguments');
        foreach ($args as $firstArg) {
            return $firstArg instanceof ConstantExpression
                && \is_string($firstArg->getAttribute('value'))
                && '' !== trim($firstArg->getAttribute('value'));
        }

        return false;
    }

    /**
     * @param VersionMap $versions
     */
    private function varKey(string $varName, array $versions): string
    {
        return $varName.'#'.($versions[$varName] ?? 0);
    }

    /**
     * @param VersionMap $rhsVersions
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     */
    private function assignExpression(
        string $varName,
        Node $expr,
        array $rhsVersions,
        array &$versions,
        array &$versionBindings,
    ): void {
        $version = ++$this->nextVersion;
        $versions[$varName] = $version;
        $versionBindings[$varName.'#'.$version] = [
            'kind' => 'expr',
            'expr' => $expr,
            'versions' => $rhsVersions,
        ];
    }

    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     */
    private function assignOpaque(string $varName, array &$versions, array &$versionBindings): void
    {
        $version = ++$this->nextVersion;
        $versions[$varName] = $version;
        $versionBindings[$varName.'#'.$version] = ['kind' => 'opaque'];
    }

    /**
     * @return list<string>
     */
    private function setNodeAssignedNames(SetNode $setNode): array
    {
        $names = [];
        foreach ($setNode->getNode('names') as $nameNode) {
            $name = $this->assignedVariableName($nameNode);
            if (null !== $name) {
                $names[] = $name;
            }
        }

        return $names;
    }

    private function assignedVariableName(Node $node): ?string
    {
        if ($node instanceof AssignContextVariable || $node instanceof NameExpression) {
            return (string) $node->getAttribute('name');
        }

        return null;
    }

    /**
     * Bump any variable mutated by an inline assignment expression (`SetBinary`, destructuring set, etc.).
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     */
    private function invalidateInlineAssignments(Node $node, array &$versions, array &$versionBindings): void
    {
        foreach ($this->collectAssignedVariableNames($node) as $varName) {
            $this->assignOpaque($varName, $versions, $versionBindings);
        }
    }

    /**
     * Collect variable names assigned within a subtree that can affect its enclosing Twig scope.
     *
     * @return list<string>
     */
    private function collectAssignedVariableNames(Node $node): array
    {
        /** @var array<string, true> $names */
        $names = [];
        $this->gatherAssignedVariableNames($node, $names);

        return array_keys($names);
    }

    /**
     * @param array<string, true> $names
     */
    private function gatherAssignedVariableNames(Node $node, array &$names): void
    {
        if ($node instanceof WithNode || $node instanceof BlockNode || $node instanceof ModuleNode) {
            return;
        }

        if ($node instanceof ForNode) {
            if ($node->hasNode('seq')) {
                $this->gatherAssignedVariableNames($node->getNode('seq'), $names);
            }
            /** @var array<string, true> $innerScoped */
            $innerScoped = ['loop' => true];
            foreach (['key_target', 'value_target'] as $targetKey) {
                if ($node->hasNode($targetKey)) {
                    $targetName = $this->assignedVariableName($node->getNode($targetKey));
                    if (null !== $targetName) {
                        $innerScoped[$targetName] = true;
                    }
                }
            }
            /** @var array<string, true> $innerNames */
            $innerNames = [];
            $this->gatherAssignedVariableNames($node->getNode('body'), $innerNames);
            if ($node->hasNode('else')) {
                $this->gatherAssignedVariableNames($node->getNode('else'), $innerNames);
            }
            foreach (array_keys($innerNames) as $innerName) {
                if (!isset($innerScoped[$innerName])) {
                    $names[$innerName] = true;
                }
            }

            return;
        }

        if ($node instanceof AssignContextVariable) {
            $names[(string) $node->getAttribute('name')] = true;

            return;
        }

        if ($node instanceof SetNode) {
            foreach ($this->setNodeAssignedNames($node) as $assignedName) {
                $names[$assignedName] = true;
            }
            $this->gatherAssignedVariableNames($node->getNode('values'), $names);

            return;
        }

        foreach ($node as $child) {
            $this->gatherAssignedVariableNames($child, $names);
        }
    }

    /**
     * Merge exit version maps from control-flow branches: variables untouched across all branches keep
     * their incoming version, while any variable whose version differs on any branch receives a fresh
     * phi version combining every branch's version key.
     *
     * @param VersionMap $entryVersions
     * @param list<VersionMap> $exitVersionMaps
     * @param VersionBindings $versionBindings
     * @return VersionMap
     */
    private function mergeBranchVersions(array $entryVersions, array $exitVersionMaps, array &$versionBindings): array
    {
        if ([] === $exitVersionMaps) {
            return $entryVersions;
        }

        /** @var array<string, true> $allVarNames */
        $allVarNames = [];
        foreach (array_keys($entryVersions) as $name) {
            $allVarNames[$name] = true;
        }
        foreach ($exitVersionMaps as $map) {
            foreach (array_keys($map) as $name) {
                $allVarNames[$name] = true;
            }
        }

        /** @var VersionMap $merged */
        $merged = [];
        foreach (array_keys($allVarNames) as $varName) {
            /** @var list<int> $uniqueVersions */
            $uniqueVersions = [];
            foreach ($exitVersionMaps as $map) {
                $v = $map[$varName] ?? 0;
                if (!\in_array($v, $uniqueVersions, true)) {
                    $uniqueVersions[] = $v;
                }
            }

            if (1 === \count($uniqueVersions)) {
                if (0 !== $uniqueVersions[0]) {
                    $merged[$varName] = $uniqueVersions[0];
                }
                continue;
            }

            $mergedVersion = ++$this->nextVersion;
            $merged[$varName] = $mergedVersion;
            $phiKeys = [];
            foreach ($uniqueVersions as $v) {
                $phiKeys[] = $varName.'#'.$v;
            }
            $versionBindings[$varName.'#'.$mergedVersion] = [
                'kind' => 'phi',
                'keys' => $phiKeys,
            ];
        }

        return $merged;
    }

    /**
     * Resolve plain variable-to-variable aliases (e.g. `set b = a`) to a canonical version key while
     * preserving version distinctions whenever a variable is reassigned.
     *
     * @param VersionBindings $versionBindings
     */
    private function canonicalVarKey(string $key, array $versionBindings): string
    {
        /** @var array<string, true> $visited */
        $visited = [];
        $current = $key;

        while (isset($versionBindings[$current]) && !isset($visited[$current])) {
            $visited[$current] = true;
            $binding = $versionBindings[$current];
            if ('expr' !== $binding['kind']) {
                break;
            }
            $aliasName = $this->variableName($binding['expr']);
            if (null === $aliasName) {
                break;
            }
            $current = $this->varKey($aliasName, $binding['versions']);
        }

        return $current;
    }

    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    private function isSameOriginSanitized(Node $expr, array $versions, array $versionBindings, array $visitedKeys = []): bool
    {
        $expr = $this->unwrapAutoEscape($expr);

        if ($expr instanceof FilterExpression && 'uxor_safe_url' === $this->filterName($expr)) {
            return $this->hasSameOriginNullArguments($expr->getNode('arguments'));
        }

        if ($expr instanceof ConditionalTernary) {
            $left = $expr->getNode('left');
            $right = $expr->getNode('right');
            $leftSafe = $this->isSameOriginSanitized($left, $versions, $versionBindings, $visitedKeys);
            $rightSafe = $this->isSameOriginSanitized($right, $versions, $versionBindings, $visitedKeys);
            $leftNull = $this->isNullExpression($left, $versions, $versionBindings, $visitedKeys);
            $rightNull = $this->isNullExpression($right, $versions, $versionBindings, $visitedKeys);

            return ($leftSafe || $rightSafe) && ($leftSafe || $leftNull) && ($rightSafe || $rightNull);
        }

        if ($expr instanceof ElvisBinary || $expr instanceof NullCoalesceBinary) {
            $left = $expr->getNode('left');
            $right = $expr->getNode('right');
            $leftSafe = $this->isSameOriginSanitized($left, $versions, $versionBindings, $visitedKeys);
            $rightSafe = $this->isSameOriginSanitized($right, $versions, $versionBindings, $visitedKeys);
            $leftNull = $this->isNullExpression($left, $versions, $versionBindings, $visitedKeys);
            $rightNull = $this->isNullExpression($right, $versions, $versionBindings, $visitedKeys);

            return ($leftSafe || $rightSafe) && ($leftSafe || $leftNull) && ($rightSafe || $rightNull);
        }

        if ($expr instanceof ConditionalExpression) {
            $expr2 = $expr->hasNode('expr2') ? $expr->getNode('expr2') : $expr->getNode('expr1');
            $expr3 = $expr->getNode('expr3');
            $leftSafe = $this->isSameOriginSanitized($expr2, $versions, $versionBindings, $visitedKeys);
            $rightSafe = $this->isSameOriginSanitized($expr3, $versions, $versionBindings, $visitedKeys);
            $leftNull = $this->isNullExpression($expr2, $versions, $versionBindings, $visitedKeys);
            $rightNull = $this->isNullExpression($expr3, $versions, $versionBindings, $visitedKeys);

            return ($leftSafe || $rightSafe) && ($leftSafe || $leftNull) && ($rightSafe || $rightNull);
        }

        $varName = $this->variableName($expr);
        if (null !== $varName) {
            return $this->isVersionKeySameOriginSanitized($this->varKey($varName, $versions), $versionBindings, $visitedKeys);
        }

        return false;
    }

    /**
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    private function isVersionKeySameOriginSanitized(string $key, array $versionBindings, array $visitedKeys = []): bool
    {
        if (!isset($versionBindings[$key]) || isset($visitedKeys[$key])) {
            return false;
        }

        $visitedKeys[$key] = true;
        $binding = $versionBindings[$key];

        if ('expr' === $binding['kind']) {
            return $this->isSameOriginSanitized($binding['expr'], $binding['versions'], $versionBindings, $visitedKeys);
        }

        if ('phi' === $binding['kind']) {
            if ([] === $binding['keys']) {
                return false;
            }
            $hasSafe = false;
            foreach ($binding['keys'] as $branchKey) {
                if ($this->isVersionKeySameOriginSanitized($branchKey, $versionBindings, $visitedKeys)) {
                    $hasSafe = true;
                    continue;
                }
                if ($this->isVersionKeyNullConstant($branchKey, $versionBindings, $visitedKeys)) {
                    continue;
                }

                return false;
            }

            return $hasSafe;
        }

        return false;
    }

    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    private function isNullExpression(Node $expr, array $versions, array $versionBindings, array $visitedKeys = []): bool
    {
        $expr = $this->unwrapAutoEscape($expr);
        if ($this->isNullConstant($expr)) {
            return true;
        }

        $varName = $this->variableName($expr);
        if (null !== $varName) {
            return $this->isVersionKeyNullConstant($this->varKey($varName, $versions), $versionBindings, $visitedKeys);
        }

        return false;
    }

    /**
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    private function isVersionKeyNullConstant(string $key, array $versionBindings, array $visitedKeys = []): bool
    {
        if (!isset($versionBindings[$key]) || isset($visitedKeys[$key])) {
            return false;
        }

        $visitedKeys[$key] = true;
        $binding = $versionBindings[$key];

        if ('expr' === $binding['kind']) {
            return $this->isNullExpression($binding['expr'], $binding['versions'], $versionBindings, $visitedKeys);
        }

        if ('phi' === $binding['kind']) {
            if ([] === $binding['keys']) {
                return false;
            }
            foreach ($binding['keys'] as $branchKey) {
                if (!$this->isVersionKeyNullConstant($branchKey, $versionBindings, $visitedKeys)) {
                    return false;
                }
            }

            return true;
        }

        return false;
    }

    private function hasSameOriginNullArguments(Node $arguments): bool
    {
        $positional = [];
        $named = [];
        foreach ($arguments as $key => $arg) {
            if (\is_string($key)) {
                $named[$key] = $arg;
            } else {
                $positional[] = $arg;
            }
        }

        $policy = $named['policy'] ?? ($positional[0] ?? null);
        $fallback = $named['fallback'] ?? ($positional[1] ?? null);

        return $policy instanceof ConstantExpression
            && 'same_origin' === $policy->getAttribute('value')
            && $fallback instanceof ConstantExpression
            && null === $fallback->getAttribute('value');
    }

    /**
     * @param list<Assumption> $assumptions
     * @param VersionBindings $versionBindings
     */
    private function isVariableGuarded(string $targetCanonicalKey, array $assumptions, array $versionBindings): bool
    {
        foreach ($assumptions as $assumption) {
            if ($this->provesTargetNonNull($assumption['expr'], $assumption['truthy'], $assumption['versions'], $targetCanonicalKey, null, $versionBindings)) {
                return true;
            }
        }

        return false;
    }

    /**
     * @param VersionMap $targetVersions
     * @param list<Assumption> $assumptions
     * @param VersionBindings $versionBindings
     */
    private function isExpressionGuarded(Node $targetExpr, array $targetVersions, array $assumptions, array $versionBindings): bool
    {
        $targetSignature = $this->expressionSignature($targetExpr, $targetVersions, $versionBindings);
        foreach ($assumptions as $assumption) {
            if ($this->provesTargetNonNull($assumption['expr'], $assumption['truthy'], $assumption['versions'], null, $targetSignature, $versionBindings)) {
                return true;
            }
        }

        return false;
    }

    /**
     * Sound propositional proof over Twig AST boolean/test expressions: returns true only when
     * `($expr === $assumedTruthy)` (evaluated under `$exprVersions`) logically implies the target
     * (either `$targetCanonicalVarKey` or `$targetExprSignature`) is non-null and non-empty.
     *
     * @param VersionMap $exprVersions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    private function provesTargetNonNull(
        Node $expr,
        bool $assumedTruthy,
        array $exprVersions,
        ?string $targetCanonicalVarKey,
        ?string $targetExprSignature,
        array $versionBindings,
        array $visitedKeys = [],
    ): bool {
        $expr = $this->unwrapAutoEscape($expr);
        if ($expr instanceof TrueTest) {
            return $this->provesTargetNonNull(
                $expr->getNode('node'),
                $assumedTruthy,
                $exprVersions,
                $targetCanonicalVarKey,
                $targetExprSignature,
                $versionBindings,
                $visitedKeys,
            );
        }

        if ($expr instanceof AndBinary) {
            $left = $expr->getNode('left');
            $right = $expr->getNode('right');

            return $assumedTruthy
                ? ($this->provesTargetNonNull($left, true, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings, $visitedKeys)
                    || $this->provesTargetNonNull($right, true, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings, $visitedKeys))
                : ($this->provesTargetNonNull($left, false, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings, $visitedKeys)
                    && $this->provesTargetNonNull($right, false, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings, $visitedKeys));
        }

        if ($expr instanceof OrBinary) {
            $left = $expr->getNode('left');
            $right = $expr->getNode('right');

            return $assumedTruthy
                ? ($this->provesTargetNonNull($left, true, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings, $visitedKeys)
                    && $this->provesTargetNonNull($right, true, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings, $visitedKeys))
                : ($this->provesTargetNonNull($left, false, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings, $visitedKeys)
                    || $this->provesTargetNonNull($right, false, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings, $visitedKeys));
        }

        if ($expr instanceof NotUnary) {
            return $this->provesTargetNonNull(
                $expr->getNode('node'),
                !$assumedTruthy,
                $exprVersions,
                $targetCanonicalVarKey,
                $targetExprSignature,
                $versionBindings,
                $visitedKeys,
            );
        }

        if ($expr instanceof NullTest) {
            // `target is null` being false proves `target !== null`.
            return !$assumedTruthy && $this->matchesTarget($expr->getNode('node'), $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings);
        }

        if ($expr instanceof SameasTest) {
            $arg = null;
            foreach ($expr->getNode('arguments') as $candidate) {
                $arg = $candidate;
                break;
            }
            if (null === $arg) {
                return false;
            }

            return $this->strictIdentityProvesTargetNonNull(
                $expr->getNode('node'),
                $arg,
                $assumedTruthy,
                $exprVersions,
                $targetCanonicalVarKey,
                $targetExprSignature,
                $versionBindings,
                $visitedKeys,
            );
        }

        if ($expr instanceof TestExpression && 'empty' === (string) $expr->getAttribute('name')) {
            // `target is empty` being false proves `target` is non-empty and non-null.
            return !$assumedTruthy && $this->matchesTarget($expr->getNode('node'), $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings);
        }

        if ($expr instanceof SameAsBinary) {
            return $this->strictIdentityProvesTargetNonNull(
                $expr->getNode('left'),
                $expr->getNode('right'),
                $assumedTruthy,
                $exprVersions,
                $targetCanonicalVarKey,
                $targetExprSignature,
                $versionBindings,
                $visitedKeys,
            );
        }

        if ($expr instanceof NotSameAsBinary) {
            return $this->strictIdentityProvesTargetNonNull(
                $expr->getNode('left'),
                $expr->getNode('right'),
                !$assumedTruthy,
                $exprVersions,
                $targetCanonicalVarKey,
                $targetExprSignature,
                $versionBindings,
                $visitedKeys,
            );
        }

        if ($expr instanceof EqualBinary) {
            return $this->looseEqualityProvesTargetNonNull(
                $expr->getNode('left'),
                $expr->getNode('right'),
                $assumedTruthy,
                $exprVersions,
                $targetCanonicalVarKey,
                $targetExprSignature,
                $versionBindings,
                $visitedKeys,
            );
        }

        if ($expr instanceof NotEqualBinary) {
            return $this->looseEqualityProvesTargetNonNull(
                $expr->getNode('left'),
                $expr->getNode('right'),
                !$assumedTruthy,
                $exprVersions,
                $targetCanonicalVarKey,
                $targetExprSignature,
                $versionBindings,
                $visitedKeys,
            );
        }

        if ($this->matchesTarget($expr, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings)) {
            return $assumedTruthy;
        }

        $name = $this->variableName($expr);
        if (null !== $name) {
            $key = $this->varKey($name, $exprVersions);
            if (isset($versionBindings[$key]) && !isset($visitedKeys[$key])) {
                $visitedKeys[$key] = true;
                $binding = $versionBindings[$key];
                if ('expr' === $binding['kind']) {
                    return $this->provesTargetNonNull(
                        $binding['expr'],
                        $assumedTruthy,
                        $binding['versions'],
                        $targetCanonicalVarKey,
                        $targetExprSignature,
                        $versionBindings,
                        $visitedKeys,
                    );
                }
            }
        }

        return false;
    }

    /**
     * Evaluate strict identity (`===` / `is same as`) under polarity `$mustBeIdentical`:
     * - When `$mustBeIdentical` is false (`target !== other`), ONLY `other === null` proves `target` is
     *   non-null (`null !== false` and `null !== ''` are both true in PHP/Twig).
     * - When `$mustBeIdentical` is true (`target === other`), `other` must be a non-null, non-empty,
     *   non-false literal (so `=== null`, `=== false`, and `=== ''` never count as non-null non-empty).
     * - Also supports strict boolean checks against a derived guard variable (`flag === true` /
     *   `flag === false`), while never treating `flag !== false` as truthy.
     *
     * @param VersionMap $exprVersions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    private function strictIdentityProvesTargetNonNull(
        Node $left,
        Node $right,
        bool $mustBeIdentical,
        array $exprVersions,
        ?string $targetCanonicalVarKey,
        ?string $targetExprSignature,
        array $versionBindings,
        array $visitedKeys,
    ): bool {
        $other = $this->otherSideOfTarget($left, $right, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings);
        if (null !== $other) {
            if (!$mustBeIdentical) {
                return $this->isNullConstant($other);
            }

            return $this->isStrictNonNullNonEmptyConstant($other);
        }

        if (!$mustBeIdentical) {
            return false;
        }

        $boolCheck = $this->booleanConstantComparison($left, $right);
        if (null === $boolCheck) {
            return false;
        }

        return $this->provesTargetNonNull(
            $boolCheck['expr'],
            $boolCheck['expected'],
            $exprVersions,
            $targetCanonicalVarKey,
            $targetExprSignature,
            $versionBindings,
            $visitedKeys,
        );
    }

    /**
     * Evaluate PHP 8 loose equality (`==` / `!=`) under polarity `$mustBeEqual`:
     * - When `$mustBeEqual` is false (`target != other`), `other` must be `null`, `''`, or `false`
     *   (in PHP 8+, all three loosely equal `null`, `''`, and `false`, so inequality rules out all three).
     * - When `$mustBeEqual` is true (`target == other`), `other` must be a truthy non-whitespace constant
     *   (ruling out `null`, `''`, `false`, `0`, `'0'`, and whitespace-only strings).
     * - Also supports loose boolean checks against a derived guard variable (`flag == true`,
     *   `flag == false`, `flag != false`, `flag != true`).
     *
     * @param VersionMap $exprVersions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    private function looseEqualityProvesTargetNonNull(
        Node $left,
        Node $right,
        bool $mustBeEqual,
        array $exprVersions,
        ?string $targetCanonicalVarKey,
        ?string $targetExprSignature,
        array $versionBindings,
        array $visitedKeys,
    ): bool {
        $other = $this->otherSideOfTarget($left, $right, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings);
        if (null !== $other) {
            if (!$mustBeEqual) {
                return $this->isLooseFalsyNullEquivalentConstant($other);
            }

            return $this->isLooseNonNullNonEmptyConstant($other);
        }

        $boolCheck = $this->booleanConstantComparison($left, $right);
        if (null === $boolCheck) {
            return false;
        }

        $expectedTruthy = $mustBeEqual ? $boolCheck['expected'] : !$boolCheck['expected'];

        return $this->provesTargetNonNull(
            $boolCheck['expr'],
            $expectedTruthy,
            $exprVersions,
            $targetCanonicalVarKey,
            $targetExprSignature,
            $versionBindings,
            $visitedKeys,
        );
    }

    /**
     * @param VersionMap $exprVersions
     * @param VersionBindings $versionBindings
     */
    private function matchesTarget(
        Node $node,
        array $exprVersions,
        ?string $targetCanonicalVarKey,
        ?string $targetExprSignature,
        array $versionBindings,
    ): bool {
        if (null !== $targetCanonicalVarKey) {
            $name = $this->variableName($node);

            return null !== $name
                && $this->canonicalVarKey($this->varKey($name, $exprVersions), $versionBindings) === $targetCanonicalVarKey;
        }

        if (null !== $targetExprSignature) {
            return $this->expressionSignature($node, $exprVersions, $versionBindings) === $targetExprSignature;
        }

        return false;
    }

    /**
     * @param VersionMap $exprVersions
     * @param VersionBindings $versionBindings
     */
    private function otherSideOfTarget(
        Node $left,
        Node $right,
        array $exprVersions,
        ?string $targetCanonicalVarKey,
        ?string $targetExprSignature,
        array $versionBindings,
    ): ?Node {
        if ($this->matchesTarget($left, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings)) {
            return $right;
        }
        if ($this->matchesTarget($right, $exprVersions, $targetCanonicalVarKey, $targetExprSignature, $versionBindings)) {
            return $left;
        }

        return null;
    }

    /**
     * @return array{expr: Node, expected: bool}|null
     */
    private function booleanConstantComparison(Node $left, Node $right): ?array
    {
        $leftUnwrapped = $this->unwrapAutoEscape($left);
        $rightUnwrapped = $this->unwrapAutoEscape($right);

        if ($rightUnwrapped instanceof ConstantExpression && \is_bool($rightUnwrapped->getAttribute('value'))) {
            return ['expr' => $leftUnwrapped, 'expected' => $rightUnwrapped->getAttribute('value')];
        }
        if ($leftUnwrapped instanceof ConstantExpression && \is_bool($leftUnwrapped->getAttribute('value'))) {
            return ['expr' => $rightUnwrapped, 'expected' => $leftUnwrapped->getAttribute('value')];
        }

        return null;
    }

    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     */
    private function expressionSignature(Node $node, array $versions, array $versionBindings): string
    {
        $node = $this->unwrapAutoEscape($node);
        while ($node instanceof TrueTest) {
            $node = $this->unwrapAutoEscape($node->getNode('node'));
        }
        $varName = $this->variableName($node);
        if (null !== $varName) {
            return 'VAR:'.$this->canonicalVarKey($this->varKey($varName, $versions), $versionBindings);
        }
        $parts = [$node::class];
        foreach (['name', 'value'] as $attr) {
            if ($node->hasAttribute($attr)) {
                $parts[] = $attr.'='.json_encode($node->getAttribute($attr));
            }
        }
        foreach ($node as $key => $child) {
            $parts[] = $key.':'.$this->expressionSignature($child, $versions, $versionBindings);
        }

        return implode('|', $parts);
    }

    private function isNullConstant(Node $node): bool
    {
        $node = $this->unwrapAutoEscape($node);

        return $node instanceof ConstantExpression && null === $node->getAttribute('value');
    }

    private function isStrictNonNullNonEmptyConstant(Node $node): bool
    {
        $node = $this->unwrapAutoEscape($node);
        if (!$node instanceof ConstantExpression) {
            return false;
        }
        $value = $node->getAttribute('value');

        return null !== $value && false !== $value && (!\is_string($value) || '' !== trim($value));
    }

    private function isLooseFalsyNullEquivalentConstant(Node $node): bool
    {
        $node = $this->unwrapAutoEscape($node);
        if (!$node instanceof ConstantExpression) {
            return false;
        }
        $value = $node->getAttribute('value');

        return null === $value || '' === $value || false === $value;
    }

    private function isLooseNonNullNonEmptyConstant(Node $node): bool
    {
        $node = $this->unwrapAutoEscape($node);
        if (!$node instanceof ConstantExpression) {
            return false;
        }
        $value = $node->getAttribute('value');

        return (bool) $value && (!\is_string($value) || '' !== trim($value));
    }

    /**
     * Audit any `|raw` HTML emissions inside a `PrintNode` expression by expanding them through SSA
     * variable bindings, concatenations, conditionals (including Elvis `a ?: b`), null coalescing,
     * lookup maps, and string filters, then running the resulting HTML stream through the same POST
     * `<form>`, submit-control, and CSRF `<input>` validators used for literal `TextNode`s.
     *
     * Fails closed whenever:
     * - a conditional/multi-branch `|raw` expression leaves an unclosed/split `<form>`/`<button>`/`<input>`
     *   open-tag state or inconsistent `<form>` nesting state across branches,
     * - static branch expansion exceeds `MAX_RAW_BRANCHES`, or
     * - an output-producing filter feeding `|raw` cannot be verified statically.
     *
     * @param OpenTag|null $openTag
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param list<string> $problems
     */
    private function auditRawPrintExpression(
        Node $expr,
        int $line,
        ?array &$openTag,
        string $templatePath,
        array $versions,
        array $versionBindings,
        array $assumptions,
        array &$formStack,
        int &$checked,
        array &$problems,
    ): bool {
        $rawTargets = $this->collectRawTargets($expr, $versions, [], false);
        if ([] === $rawTargets && $this->autoescapeOff) {
            $rawTargets = [['expr' => $expr, 'assumptions' => [], 'line' => $line, 'conditional' => false]];
        }
        if ([] === $rawTargets) {
            return false;
        }

        $handledAny = false;
        foreach ($rawTargets as $target) {
            $targetLine = $target['line'] > 0 ? $target['line'] : $line;
            $expansion = $this->expandRawExpression($target['expr'], $versions, $versionBindings, $target['assumptions']);
            $branches = $expansion['branches'];

            if ($expansion['overflow']) {
                $handledAny = true;
                $problems[] = \sprintf(
                    '%s:%d: |raw expression exceeds static branch expansion budget (%d) and cannot be verified safe',
                    $templatePath,
                    $targetLine,
                    self::MAX_RAW_BRANCHES,
                );
            }
            foreach ($expansion['unverifiableReasons'] as $reason) {
                $handledAny = true;
                $problems[] = \sprintf('%s:%d: %s', $templatePath, $targetLine, $reason);
            }

            if ([] === $branches) {
                continue;
            }

            $isMultiBranch = $target['conditional']
                || [] !== $target['assumptions']
                || \count($branches) > 1
                || [] !== $branches[0]['assumptions'];

            if (!$isMultiBranch) {
                $branchParts = $branches[0]['parts'];
                if (!$this->rawPartsContainText($branchParts) && null === $openTag) {
                    continue;
                }
                $handledAny = true;
                $this->consumeHtmlParts(
                    $branchParts,
                    $targetLine,
                    $openTag,
                    $templatePath,
                    $versionBindings,
                    $assumptions,
                    $formStack,
                    $checked,
                    $problems,
                );
                continue;
            }

            $anyBranchHasText = $this->rawExpansionContainsText($expansion);
            if (!$anyBranchHasText && null === $openTag) {
                continue;
            }

            $handledAny = true;
            $entryOpenTag = $openTag;
            $entryFormStack = $formStack;
            /** @var list<array{openTag: OpenTag|null, formStack: list<FormContext>}> $exitStates */
            $exitStates = [];

            foreach ($branches as $branch) {
                $branchOpenTag = $entryOpenTag;
                $branchFormStack = $entryFormStack;
                $branchAssumptions = array_merge($assumptions, $branch['assumptions']);
                $this->consumeHtmlParts(
                    $branch['parts'],
                    $targetLine,
                    $branchOpenTag,
                    $templatePath,
                    $versionBindings,
                    $branchAssumptions,
                    $branchFormStack,
                    $checked,
                    $problems,
                );
                $exitStates[] = [
                    'openTag' => $branchOpenTag,
                    'formStack' => $branchFormStack,
                ];
            }
            if ($target['conditional'] || [] !== $target['assumptions']) {
                $exitStates[] = [
                    'openTag' => $entryOpenTag,
                    'formStack' => $entryFormStack,
                ];
            }

            /** @var OpenTag|null $anyUnclosedOpenTag */
            $anyUnclosedOpenTag = null;
            $firstOpenTag = $exitStates[0]['openTag'];
            $firstFormStack = $exitStates[0]['formStack'];
            $openTagsMatch = true;
            $formStacksMatch = true;
            /** @var list<list<FormContext>> $exitStacks */
            $exitStacks = [];

            foreach ($exitStates as $state) {
                if (null === $anyUnclosedOpenTag && null !== $state['openTag']) {
                    $anyUnclosedOpenTag = $state['openTag'];
                }
                if ($state['openTag'] !== $firstOpenTag) {
                    $openTagsMatch = false;
                }
                if ($state['formStack'] !== $firstFormStack) {
                    $formStacksMatch = false;
                }
                $exitStacks[] = $state['formStack'];
            }

            if (null !== $anyUnclosedOpenTag) {
                $problems[] = \sprintf(
                    '%s:%d: conditional |raw expression leaves an unclosed/split <%s> tag state across branches',
                    $templatePath,
                    $targetLine,
                    $anyUnclosedOpenTag['tag'],
                );
            }
            if (!$formStacksMatch) {
                $problems[] = \sprintf(
                    '%s:%d: conditional |raw expression leaves inconsistent <form> nesting state across branches',
                    $templatePath,
                    $targetLine,
                );
            }

            $formStack = $this->mergeBranchFormStacks($entryFormStack, $exitStacks);
            if ($openTagsMatch) {
                $openTag = $firstOpenTag;
            } elseif (null !== $anyUnclosedOpenTag) {
                $openTag = $anyUnclosedOpenTag;
            } else {
                $openTag = null;
            }
        }

        return $handledAny;
    }

    /**
     * Collect every `|raw` filter target inside an expression while preserving inline branch
     * polarity and conditional-evaluation status from enclosing ternaries, Elvis, null coalescing,
     * and `|default` operators.
     *
     * @param VersionMap $versions
     * @param list<Assumption> $branchAssumptions
     * @return list<RawTarget>
     */
    private function collectRawTargets(Node $node, array $versions, array $branchAssumptions, bool $inConditional): array
    {
        if ($node instanceof FilterExpression && 'raw' === $this->filterName($node)) {
            return [[
                'expr' => $node->getNode('node'),
                'assumptions' => $branchAssumptions,
                'line' => $node->getTemplateLine(),
                'conditional' => $inConditional,
            ]];
        }

        if ($node instanceof ConditionalTernary) {
            $test = $node->getNode('test');
            $out = $this->collectRawTargets($test, $versions, $branchAssumptions, $inConditional);
            if ($node->hasNode('left')) {
                $trueAssumptions = $branchAssumptions;
                $trueAssumptions[] = ['expr' => $test, 'truthy' => true, 'versions' => $versions];
                foreach ($this->collectRawTargets($node->getNode('left'), $versions, $trueAssumptions, true) as $target) {
                    $out[] = $target;
                }
            }
            if ($node->hasNode('right')) {
                $falseAssumptions = $branchAssumptions;
                $falseAssumptions[] = ['expr' => $test, 'truthy' => false, 'versions' => $versions];
                foreach ($this->collectRawTargets($node->getNode('right'), $versions, $falseAssumptions, true) as $target) {
                    $out[] = $target;
                }
            }

            return $out;
        }

        if ($node instanceof ConditionalExpression) {
            $test = $node->getNode('expr1');
            $out = $this->collectRawTargets($test, $versions, $branchAssumptions, $inConditional);
            if ($node->hasNode('expr2')) {
                $trueAssumptions = $branchAssumptions;
                $trueAssumptions[] = ['expr' => $test, 'truthy' => true, 'versions' => $versions];
                foreach ($this->collectRawTargets($node->getNode('expr2'), $versions, $trueAssumptions, true) as $target) {
                    $out[] = $target;
                }
            }
            if ($node->hasNode('expr3')) {
                $falseAssumptions = $branchAssumptions;
                $falseAssumptions[] = ['expr' => $test, 'truthy' => false, 'versions' => $versions];
                foreach ($this->collectRawTargets($node->getNode('expr3'), $versions, $falseAssumptions, true) as $target) {
                    $out[] = $target;
                }
            }

            return $out;
        }

        if ($node instanceof ElvisBinary) {
            $left = $node->getNode('left');
            $trueAssumptions = $branchAssumptions;
            $trueAssumptions[] = ['expr' => $left, 'truthy' => true, 'versions' => $versions];
            $falseAssumptions = $branchAssumptions;
            $falseAssumptions[] = ['expr' => $left, 'truthy' => false, 'versions' => $versions];

            return array_merge(
                $this->collectRawTargets($left, $versions, $trueAssumptions, true),
                $this->collectRawTargets($node->getNode('right'), $versions, $falseAssumptions, true),
            );
        }

        if ($node instanceof NullCoalesceBinary) {
            return array_merge(
                $this->collectRawTargets($node->getNode('left'), $versions, $branchAssumptions, true),
                $this->collectRawTargets($node->getNode('right'), $versions, $branchAssumptions, true),
            );
        }

        if ($node instanceof DefaultFilter) {
            return $this->collectRawTargets($node->getNode('node'), $versions, $branchAssumptions, true);
        }

        if ($node instanceof FilterExpression && 'default' === $this->filterName($node)) {
            return array_merge(
                $this->collectRawTargets($node->getNode('node'), $versions, $branchAssumptions, true),
                $this->collectRawTargets($node->getNode('arguments'), $versions, $branchAssumptions, true),
            );
        }

        $out = [];
        foreach ($node as $child) {
            foreach ($this->collectRawTargets($child, $versions, $branchAssumptions, $inConditional) as $target) {
                $out[] = $target;
            }
        }

        return $out;
    }

    /**
     * Expand an expression feeding `|raw` into candidate HTML/expression streams, tracking explicit
     * branch-budget overflow and unverifiable output-producing filter reasons so callers fail closed.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $branchAssumptions
     * @param array<string, true> $visitedKeys
     * @return RawExpansion
     */
    private function expandRawExpression(
        Node $expr,
        array $versions,
        array $versionBindings,
        array $branchAssumptions,
        array $visitedKeys = [],
    ): array {
        if ($expr instanceof ConstantExpression) {
            $val = $expr->getAttribute('value');
            if (\is_string($val)) {
                return [
                    'branches' => [['parts' => [['kind' => 'text', 'text' => $val]], 'assumptions' => $branchAssumptions]],
                    'overflow' => false,
                    'unverifiableReasons' => [],
                ];
            }

            return [
                'branches' => [['parts' => [], 'assumptions' => $branchAssumptions]],
                'overflow' => false,
                'unverifiableReasons' => [],
            ];
        }

        if ($expr instanceof EscapeFilter) {
            return [
                'branches' => [[
                    'parts' => [['kind' => 'expr', 'node' => $this->unwrapAutoEscape($expr), 'versions' => $versions]],
                    'assumptions' => $branchAssumptions,
                ]],
                'overflow' => false,
                'unverifiableReasons' => [],
            ];
        }

        if ($expr instanceof ConcatBinary) {
            $left = $this->expandRawExpression($expr->getNode('left'), $versions, $versionBindings, $branchAssumptions, $visitedKeys);
            $right = $this->expandRawExpression($expr->getNode('right'), $versions, $versionBindings, $branchAssumptions, $visitedKeys);

            return $this->combineRawBranches($left, $right);
        }

        if ($expr instanceof ConditionalTernary) {
            $test = $expr->getNode('test');
            $trueAssumptions = $branchAssumptions;
            $trueAssumptions[] = ['expr' => $test, 'truthy' => true, 'versions' => $versions];
            $falseAssumptions = $branchAssumptions;
            $falseAssumptions[] = ['expr' => $test, 'truthy' => false, 'versions' => $versions];

            $left = $this->expandRawExpression(
                $expr->hasNode('left') ? $expr->getNode('left') : $test,
                $versions,
                $versionBindings,
                $trueAssumptions,
                $visitedKeys,
            );
            $right = $expr->hasNode('right')
                ? $this->expandRawExpression($expr->getNode('right'), $versions, $versionBindings, $falseAssumptions, $visitedKeys)
                : ['branches' => [['parts' => [], 'assumptions' => $falseAssumptions]], 'overflow' => false, 'unverifiableReasons' => []];

            return $this->mergeRawExpansions($left, $right);
        }

        if ($expr instanceof ConditionalExpression) {
            $test = $expr->getNode('expr1');
            $trueAssumptions = $branchAssumptions;
            $trueAssumptions[] = ['expr' => $test, 'truthy' => true, 'versions' => $versions];
            $falseAssumptions = $branchAssumptions;
            $falseAssumptions[] = ['expr' => $test, 'truthy' => false, 'versions' => $versions];

            $left = $this->expandRawExpression(
                $expr->hasNode('expr2') ? $expr->getNode('expr2') : $test,
                $versions,
                $versionBindings,
                $trueAssumptions,
                $visitedKeys,
            );
            $right = $expr->hasNode('expr3')
                ? $this->expandRawExpression($expr->getNode('expr3'), $versions, $versionBindings, $falseAssumptions, $visitedKeys)
                : ['branches' => [['parts' => [], 'assumptions' => $falseAssumptions]], 'overflow' => false, 'unverifiableReasons' => []];

            return $this->mergeRawExpansions($left, $right);
        }

        if ($expr instanceof ElvisBinary) {
            $leftNode = $expr->getNode('left');
            $trueAssumptions = $branchAssumptions;
            $trueAssumptions[] = ['expr' => $leftNode, 'truthy' => true, 'versions' => $versions];
            $falseAssumptions = $branchAssumptions;
            $falseAssumptions[] = ['expr' => $leftNode, 'truthy' => false, 'versions' => $versions];

            $left = $this->expandRawExpression($leftNode, $versions, $versionBindings, $trueAssumptions, $visitedKeys);
            $right = $this->expandRawExpression($expr->getNode('right'), $versions, $versionBindings, $falseAssumptions, $visitedKeys);

            return $this->mergeRawExpansions($left, $right);
        }

        if ($expr instanceof NullCoalesceBinary) {
            $left = $this->expandRawExpression($expr->getNode('left'), $versions, $versionBindings, $branchAssumptions, $visitedKeys);
            $right = $this->expandRawExpression($expr->getNode('right'), $versions, $versionBindings, $branchAssumptions, $visitedKeys);

            return $this->mergeRawExpansions($left, $right);
        }

        if ($expr instanceof DefaultFilter) {
            return $this->expandRawExpression($expr->getNode('node'), $versions, $versionBindings, $branchAssumptions, $visitedKeys);
        }

        if ($expr instanceof FilterExpression) {
            $name = $this->filterName($expr);
            if ('e' === $name || 'escape' === $name) {
                return [
                    'branches' => [[
                        'parts' => [['kind' => 'expr', 'node' => $this->unwrapAutoEscape($expr->getNode('node')), 'versions' => $versions]],
                        'assumptions' => $branchAssumptions,
                    ]],
                    'overflow' => false,
                    'unverifiableReasons' => [],
                ];
            }
            if ('uxor_safe_url' === $name) {
                return [
                    'branches' => [[
                        'parts' => [['kind' => 'expr', 'node' => $expr, 'versions' => $versions]],
                        'assumptions' => $branchAssumptions,
                    ]],
                    'overflow' => false,
                    'unverifiableReasons' => [],
                ];
            }
            if ('default' === $name) {
                $out = $this->expandRawExpression($expr->getNode('node'), $versions, $versionBindings, $branchAssumptions, $visitedKeys);
                $args = $expr->getNode('arguments');
                $defaultNode = $args->hasNode('0') ? $args->getNode('0') : ($args->hasNode('default') ? $args->getNode('default') : null);
                if (null !== $defaultNode) {
                    $out = $this->mergeRawExpansions(
                        $out,
                        $this->expandRawExpression($defaultNode, $versions, $versionBindings, $branchAssumptions, $visitedKeys),
                    );
                }

                return $out;
            }
            if ('join' === $name) {
                return $this->expandJoinRawFilter($expr, $versions, $versionBindings, $branchAssumptions, $visitedKeys);
            }
            if ('format' === $name) {
                return $this->expandFormatRawFilter($expr, $versions, $versionBindings, $branchAssumptions, $visitedKeys);
            }
            if ('replace' === $name) {
                return $this->expandReplaceRawFilter($expr, $versions, $versionBindings, $branchAssumptions, $visitedKeys);
            }
            if (\in_array($name, ['raw', 'trim', 'lower', 'upper', 'nl2br', 'spaceless'], true)) {
                return $this->expandRawExpression($expr->getNode('node'), $versions, $versionBindings, $branchAssumptions, $visitedKeys);
            }

            return [
                'branches' => [],
                'overflow' => false,
                'unverifiableReasons' => [\sprintf('unverifiable filter "|%s" feeding |raw output', '' !== $name ? $name : 'unknown')],
            ];
        }

        if ($expr instanceof GetAttrExpression) {
            $container = $this->unwrapAutoEscape($expr->getNode('node'));
            if ($container instanceof ArrayExpression && $this->arrayContainsSpread($container)) {
                return [
                    'branches' => [],
                    'overflow' => false,
                    'unverifiableReasons' => ['unverifiable spread lookup map feeding |raw output'],
                ];
            }
            $arrays = $this->resolveStaticArrays($container, $versions, $versionBindings, $visitedKeys);
            if ([] !== $arrays) {
                /** @var RawExpansion $acc */
                $acc = ['branches' => [], 'overflow' => false, 'unverifiableReasons' => []];
                foreach ($arrays as $arrayInfo) {
                    foreach ($arrayInfo['array']->getKeyValuePairs() as $pair) {
                        $sub = $this->expandRawExpression($pair['value'], $arrayInfo['versions'], $versionBindings, $branchAssumptions, $visitedKeys);
                        $acc = $this->mergeRawExpansions($acc, $sub);
                    }
                }

                return $acc;
            }
        }

        $varName = $this->variableName($expr);
        if (null !== $varName) {
            $key = $this->varKey($varName, $versions);
            $expanded = $this->expandRawVariableKey($key, $versionBindings, $branchAssumptions, $visitedKeys);
            if (null !== $expanded) {
                return $expanded;
            }
        }

        return [
            'branches' => [[
                'parts' => [['kind' => 'expr', 'node' => $expr, 'versions' => $versions]],
                'assumptions' => $branchAssumptions,
            ]],
            'overflow' => false,
            'unverifiableReasons' => [],
        ];
    }

    /**
     * Expand `|join(glue = '', and = null)` feeding `|raw`, modeling all array entries and both
     * separator operands while failing closed on non-static array targets or dynamic separators.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $branchAssumptions
     * @param array<string, true> $visitedKeys
     * @return RawExpansion
     */
    private function expandJoinRawFilter(
        FilterExpression $expr,
        array $versions,
        array $versionBindings,
        array $branchAssumptions,
        array $visitedKeys,
    ): array {
        $arrays = $this->resolveStaticArrays($expr->getNode('node'), $versions, $versionBindings, $visitedKeys);
        if ([] === $arrays) {
            return [
                'branches' => [],
                'overflow' => false,
                'unverifiableReasons' => ['unverifiable "|join" filter target feeding |raw output'],
            ];
        }

        $args = $expr->getNode('arguments');
        /** @var list<string> $reasons */
        $reasons = [];
        foreach ($args as $argNode) {
            if ($argNode instanceof SpreadUnary) {
                $reasons[] = 'unverifiable spread arguments in "|join" filter feeding |raw output';
            }
        }

        $glueNode = $args->hasNode('0') ? $args->getNode('0') : ($args->hasNode('glue') ? $args->getNode('glue') : null);
        $andNode = $args->hasNode('1') ? $args->getNode('1') : ($args->hasNode('and') ? $args->getNode('and') : null);

        if (null !== $glueNode) {
            $glueExp = $this->expandRawExpression($glueNode, $versions, $versionBindings, $branchAssumptions, $visitedKeys);
            if ($glueExp['overflow'] || [] !== $glueExp['unverifiableReasons'] || !$this->rawExpansionIsPureStaticText($glueExp)) {
                $reasons = $this->mergeUniqueStrings($reasons, array_merge(
                    $glueExp['unverifiableReasons'],
                    ['unverifiable dynamic separator in "|join" filter feeding |raw output'],
                ));
            }
        } else {
            $glueExp = [
                'branches' => [['parts' => [['kind' => 'text', 'text' => '']], 'assumptions' => $branchAssumptions]],
                'overflow' => false,
                'unverifiableReasons' => [],
            ];
        }

        /** @var RawExpansion|null $andExp */
        $andExp = null;
        if (null !== $andNode && !$this->isNullConstant($andNode)) {
            $andExp = $this->expandRawExpression($andNode, $versions, $versionBindings, $branchAssumptions, $visitedKeys);
            if ($andExp['overflow'] || [] !== $andExp['unverifiableReasons'] || !$this->rawExpansionIsPureStaticText($andExp)) {
                $reasons = $this->mergeUniqueStrings($reasons, array_merge(
                    $andExp['unverifiableReasons'],
                    ['unverifiable dynamic final separator in "|join" filter feeding |raw output'],
                ));
            }
        }

        /** @var RawExpansion $result */
        $result = ['branches' => [], 'overflow' => $glueExp['overflow'] || (null !== $andExp && $andExp['overflow']), 'unverifiableReasons' => $reasons];
        foreach ($arrays as $arrayInfo) {
            $pairs = $arrayInfo['array']->getKeyValuePairs();
            $pairCount = \count($pairs);
            /** @var RawExpansion $acc */
            $acc = [
                'branches' => [['parts' => [], 'assumptions' => $branchAssumptions]],
                'overflow' => false,
                'unverifiableReasons' => [],
            ];
            foreach ($pairs as $idx => $pair) {
                if ($idx > 0) {
                    $sepExp = ($idx === $pairCount - 1 && null !== $andExp) ? $andExp : $glueExp;
                    $acc = $this->combineRawBranches($acc, $sepExp);
                }
                $valExp = $this->expandRawExpression($pair['value'], $arrayInfo['versions'], $versionBindings, $branchAssumptions, $visitedKeys);
                $acc = $this->combineRawBranches($acc, $valExp);
            }
            $result = $this->mergeRawExpansions($result, $acc);
        }

        return $result;
    }

    /**
     * Expand `|format(...)` feeding `|raw`, modeling the format string and every format argument
     * (substituting sequential `%s` / `%%` when statically provable, and failing closed otherwise).
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $branchAssumptions
     * @param array<string, true> $visitedKeys
     * @return RawExpansion
     */
    private function expandFormatRawFilter(
        FilterExpression $expr,
        array $versions,
        array $versionBindings,
        array $branchAssumptions,
        array $visitedKeys,
    ): array {
        $fmtExp = $this->expandRawExpression($expr->getNode('node'), $versions, $versionBindings, $branchAssumptions, $visitedKeys);
        $argsNode = $expr->getNode('arguments');
        /** @var list<RawExpansion> $argExps */
        $argExps = [];
        /** @var list<string> $reasons */
        $reasons = $fmtExp['unverifiableReasons'];
        $overflow = $fmtExp['overflow'];
        $hasInvalidArgs = false;

        foreach ($argsNode as $argKey => $argNode) {
            if (\is_string($argKey) || $argNode instanceof SpreadUnary) {
                $hasInvalidArgs = true;
                $reasons = $this->mergeUniqueStrings($reasons, ['unverifiable "|format" filter arguments feeding |raw output']);
                continue;
            }
            $argExp = $this->expandRawExpression($argNode, $versions, $versionBindings, $branchAssumptions, $visitedKeys);
            $overflow = $overflow || $argExp['overflow'];
            $reasons = $this->mergeUniqueStrings($reasons, $argExp['unverifiableReasons']);
            $argExps[] = $argExp;
        }

        /** @var RawExpansion $out */
        $out = ['branches' => [], 'overflow' => $overflow, 'unverifiableReasons' => $reasons];
        if ($hasInvalidArgs) {
            foreach ($argExps as $argExp) {
                $out = $this->mergeRawExpansions($out, $argExp);
            }

            return $out;
        }

        foreach ($fmtExp['branches'] as $fmtBranch) {
            $fmtText = $this->extractStaticTextFromRawParts($fmtBranch['parts']);
            if (null === $fmtText) {
                $out['unverifiableReasons'] = $this->mergeUniqueStrings(
                    $out['unverifiableReasons'],
                    ['unverifiable dynamic format string in "|format" filter feeding |raw output'],
                );
                foreach ($argExps as $argExp) {
                    $out = $this->mergeRawExpansions($out, $argExp);
                }
                continue;
            }

            $len = \strlen($fmtText);
            $argIdx = 0;
            $literalBuf = '';
            $specValid = true;
            /** @var list<array{kind: 'text', text: string}|array{kind: 'arg', index: int}> $segments */
            $segments = [];

            for ($i = 0; $i < $len; ++$i) {
                if ('%' !== $fmtText[$i]) {
                    $literalBuf .= $fmtText[$i];
                    continue;
                }
                if ($i + 1 >= $len) {
                    $specValid = false;
                    break;
                }
                $next = $fmtText[$i + 1];
                if ('%' === $next) {
                    $literalBuf .= '%';
                    ++$i;
                    continue;
                }
                if ('s' === $next) {
                    if ('' !== $literalBuf) {
                        $segments[] = ['kind' => 'text', 'text' => $literalBuf];
                        $literalBuf = '';
                    }
                    $segments[] = ['kind' => 'arg', 'index' => $argIdx];
                    ++$argIdx;
                    ++$i;
                    continue;
                }
                $specValid = false;
                break;
            }
            if ('' !== $literalBuf) {
                $segments[] = ['kind' => 'text', 'text' => $literalBuf];
            }

            if (!$specValid || $argIdx !== \count($argExps)) {
                $out['unverifiableReasons'] = $this->mergeUniqueStrings(
                    $out['unverifiableReasons'],
                    ['unverifiable specifier or argument count in "|format" filter feeding |raw output'],
                );
                foreach ($argExps as $argExp) {
                    $out = $this->mergeRawExpansions($out, $argExp);
                }
                continue;
            }

            /** @var RawExpansion $branchAcc */
            $branchAcc = [
                'branches' => [['parts' => [], 'assumptions' => $fmtBranch['assumptions']]],
                'overflow' => false,
                'unverifiableReasons' => [],
            ];
            foreach ($segments as $segment) {
                if ('text' === $segment['kind']) {
                    $branchAcc = $this->combineRawBranches($branchAcc, [
                        'branches' => [['parts' => [['kind' => 'text', 'text' => $segment['text']]], 'assumptions' => []]],
                        'overflow' => false,
                        'unverifiableReasons' => [],
                    ]);
                } else {
                    $branchAcc = $this->combineRawBranches($branchAcc, $argExps[$segment['index']]);
                }
            }
            $out = $this->mergeRawExpansions($out, $branchAcc);
        }

        return $out;
    }

    /**
     * Expand `|replace(from)` feeding `|raw`, modeling the input string and every replacement map
     * value with exact `strtr` evaluation when static and failing closed on dynamic inputs or maps.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $branchAssumptions
     * @param array<string, true> $visitedKeys
     * @return RawExpansion
     */
    private function expandReplaceRawFilter(
        FilterExpression $expr,
        array $versions,
        array $versionBindings,
        array $branchAssumptions,
        array $visitedKeys,
    ): array {
        $inputExp = $this->expandRawExpression($expr->getNode('node'), $versions, $versionBindings, $branchAssumptions, $visitedKeys);
        $argsNode = $expr->getNode('arguments');
        $mapNode = $argsNode->hasNode('0') ? $argsNode->getNode('0') : ($argsNode->hasNode('from') ? $argsNode->getNode('from') : null);

        if (null === $mapNode || $mapNode instanceof SpreadUnary) {
            return [
                'branches' => $inputExp['branches'],
                'overflow' => $inputExp['overflow'],
                'unverifiableReasons' => $this->mergeUniqueStrings($inputExp['unverifiableReasons'], ['unverifiable "|replace" filter arguments feeding |raw output']),
            ];
        }

        $arrays = $this->resolveStaticArrays($mapNode, $versions, $versionBindings, $visitedKeys);
        if ([] === $arrays) {
            return [
                'branches' => $inputExp['branches'],
                'overflow' => $inputExp['overflow'],
                'unverifiableReasons' => $this->mergeUniqueStrings($inputExp['unverifiableReasons'], ['unverifiable dynamic replacement map in "|replace" filter feeding |raw output']),
            ];
        }

        /** @var list<string> $reasons */
        $reasons = $inputExp['unverifiableReasons'];
        $overflow = $inputExp['overflow'];

        /** @var list<array{text: string, assumptions: list<Assumption>}> $staticInputs */
        $staticInputs = [];
        $allInputsStatic = [] !== $inputExp['branches'];
        foreach ($inputExp['branches'] as $inputBranch) {
            $inputText = $this->extractStaticTextFromRawParts($inputBranch['parts']);
            if (null === $inputText) {
                $allInputsStatic = false;
                break;
            }
            $staticInputs[] = ['text' => $inputText, 'assumptions' => $inputBranch['assumptions']];
        }
        if (!$allInputsStatic) {
            $reasons = $this->mergeUniqueStrings($reasons, ['unverifiable dynamic input in "|replace" filter feeding |raw output']);
        }

        /** @var RawExpansion $out */
        $out = ['branches' => [], 'overflow' => $overflow, 'unverifiableReasons' => $reasons];

        foreach ($arrays as $arrayInfo) {
            /** @var list<array{map: array<string, string>, assumptions: list<Assumption>}> $candidateMaps */
            $candidateMaps = [['map' => [], 'assumptions' => []]];
            $mapStatic = true;

            foreach ($arrayInfo['array']->getKeyValuePairs() as $pair) {
                $keyNode = $this->unwrapAutoEscape($pair['key']);
                $valExp = $this->expandRawExpression($pair['value'], $arrayInfo['versions'], $versionBindings, $branchAssumptions, $visitedKeys);
                $out['overflow'] = $out['overflow'] || $valExp['overflow'];
                $out['unverifiableReasons'] = $this->mergeUniqueStrings($out['unverifiableReasons'], $valExp['unverifiableReasons']);

                $rawKey = $keyNode instanceof ConstantExpression ? $keyNode->getAttribute('value') : null;
                if (!\is_string($rawKey) && !\is_int($rawKey)) {
                    $mapStatic = false;
                    $out['unverifiableReasons'] = $this->mergeUniqueStrings(
                        $out['unverifiableReasons'],
                        ['unverifiable dynamic key in "|replace" filter feeding |raw output'],
                    );
                    $out = $this->mergeRawExpansions($out, $valExp);
                    continue;
                }
                $keyStr = (string) $rawKey;

                /** @var list<array{text: string, assumptions: list<Assumption>}> $valTexts */
                $valTexts = [];
                $allValsStatic = [] !== $valExp['branches'];
                foreach ($valExp['branches'] as $valBranch) {
                    $valText = $this->extractStaticTextFromRawParts($valBranch['parts']);
                    if (null === $valText) {
                        $allValsStatic = false;
                        break;
                    }
                    $valTexts[] = ['text' => $valText, 'assumptions' => $valBranch['assumptions']];
                }
                if (!$allValsStatic) {
                    $mapStatic = false;
                    $out['unverifiableReasons'] = $this->mergeUniqueStrings(
                        $out['unverifiableReasons'],
                        ['unverifiable dynamic replacement value in "|replace" filter feeding |raw output'],
                    );
                    $out = $this->mergeRawExpansions($out, $valExp);
                    continue;
                }

                if (!$mapStatic) {
                    continue;
                }

                /** @var list<array{map: array<string, string>, assumptions: list<Assumption>}> $nextMaps */
                $nextMaps = [];
                foreach ($candidateMaps as $existing) {
                    foreach ($valTexts as $valItem) {
                        if (\count($nextMaps) >= self::MAX_RAW_BRANCHES) {
                            $out['overflow'] = true;
                            break 2;
                        }
                        $updatedMap = $existing['map'];
                        $updatedMap[$keyStr] = $valItem['text'];
                        $nextMaps[] = [
                            'map' => $updatedMap,
                            'assumptions' => array_merge($existing['assumptions'], $valItem['assumptions']),
                        ];
                    }
                }
                $candidateMaps = $nextMaps;
            }

            if (!$allInputsStatic || !$mapStatic) {
                continue;
            }

            foreach ($staticInputs as $inputItem) {
                foreach ($candidateMaps as $mapItem) {
                    $replaced = strtr($inputItem['text'], $mapItem['map']);
                    $out = $this->mergeRawExpansions($out, [
                        'branches' => [[
                            'parts' => [['kind' => 'text', 'text' => $replaced]],
                            'assumptions' => array_merge($inputItem['assumptions'], $mapItem['assumptions']),
                        ]],
                        'overflow' => false,
                        'unverifiableReasons' => [],
                    ]);
                }
            }
        }

        return $out;
    }

    /**
     * Expand an SSA variable key ONLY if its binding can produce static HTML text chunks, overflow,
     * or unverifiable filter output (preserving plain value variables like `_action` as `expr` parts
     * so POST-action guards match them).
     *
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $branchAssumptions
     * @param array<string, true> $visitedKeys
     * @return RawExpansion|null
     */
    private function expandRawVariableKey(
        string $key,
        array $versionBindings,
        array $branchAssumptions,
        array $visitedKeys,
    ): ?array {
        if (!isset($versionBindings[$key]) || isset($visitedKeys[$key])) {
            return null;
        }

        $visitedKeys[$key] = true;
        $binding = $versionBindings[$key];

        if ('expr' === $binding['kind']) {
            $expansion = $this->expandRawExpression($binding['expr'], $binding['versions'], $versionBindings, $branchAssumptions, $visitedKeys);
            if ($expansion['overflow'] || [] !== $expansion['unverifiableReasons'] || $this->rawExpansionContainsText($expansion)) {
                return $expansion;
            }

            return null;
        }

        if ('phi' === $binding['kind']) {
            /** @var RawExpansion $combined */
            $combined = ['branches' => [], 'overflow' => false, 'unverifiableReasons' => []];
            $hasInteresting = false;
            foreach ($binding['keys'] as $branchKey) {
                $sub = $this->expandRawVariableKey($branchKey, $versionBindings, $branchAssumptions, $visitedKeys);
                if (null === $sub) {
                    $combined = $this->mergeRawExpansions($combined, [
                        'branches' => [['parts' => [], 'assumptions' => $branchAssumptions]],
                        'overflow' => false,
                        'unverifiableReasons' => [],
                    ]);
                    continue;
                }
                if ($sub['overflow'] || [] !== $sub['unverifiableReasons'] || $this->rawExpansionContainsText($sub)) {
                    $hasInteresting = true;
                }
                $combined = $this->mergeRawExpansions($combined, $sub);
            }

            return $hasInteresting ? $combined : null;
        }

        return null;
    }

    /**
     * Merge alternative `RawExpansion` branches without silently dropping reachable paths when
     * exceeding `MAX_RAW_BRANCHES`.
     *
     * @param RawExpansion $left
     * @param RawExpansion $right
     * @return RawExpansion
     */
    private function mergeRawExpansions(array $left, array $right): array
    {
        $reasons = $this->mergeUniqueStrings($left['unverifiableReasons'], $right['unverifiableReasons']);
        $overflow = $left['overflow'] || $right['overflow'];
        $branches = $left['branches'];

        foreach ($right['branches'] as $branch) {
            if (\count($branches) >= self::MAX_RAW_BRANCHES) {
                $overflow = true;
                break;
            }
            $branches[] = $branch;
        }

        return [
            'branches' => $branches,
            'overflow' => $overflow,
            'unverifiableReasons' => $reasons,
        ];
    }

    /**
     * @param RawExpansion $left
     * @param RawExpansion $right
     * @return RawExpansion
     */
    private function combineRawBranches(array $left, array $right): array
    {
        $reasons = $this->mergeUniqueStrings($left['unverifiableReasons'], $right['unverifiableReasons']);
        $overflow = $left['overflow'] || $right['overflow'];

        if ([] === $left['branches']) {
            return [
                'branches' => $right['branches'],
                'overflow' => $overflow,
                'unverifiableReasons' => $reasons,
            ];
        }
        if ([] === $right['branches']) {
            return [
                'branches' => $left['branches'],
                'overflow' => $overflow,
                'unverifiableReasons' => $reasons,
            ];
        }

        /** @var list<RawBranch> $out */
        $out = [];
        foreach ($left['branches'] as $l) {
            foreach ($right['branches'] as $r) {
                if (\count($out) >= self::MAX_RAW_BRANCHES) {
                    $overflow = true;
                    break 2;
                }
                $out[] = [
                    'parts' => array_merge($l['parts'], $r['parts']),
                    'assumptions' => array_merge($l['assumptions'], $r['assumptions']),
                ];
            }
        }

        return [
            'branches' => $out,
            'overflow' => $overflow,
            'unverifiableReasons' => $reasons,
        ];
    }

    /**
     * @param list<string> $left
     * @param list<string> $right
     * @return list<string>
     */
    private function mergeUniqueStrings(array $left, array $right): array
    {
        if ([] === $right) {
            return $left;
        }
        foreach ($right as $item) {
            if (!\in_array($item, $left, true)) {
                $left[] = $item;
            }
        }

        return $left;
    }

    /**
     * @param RawExpansion $expansion
     */
    private function rawExpansionContainsText(array $expansion): bool
    {
        foreach ($expansion['branches'] as $branch) {
            if ($this->rawPartsContainText($branch['parts'])) {
                return true;
            }
        }

        return false;
    }

    /**
     * @param RawExpansion $expansion
     */
    private function rawExpansionIsPureStaticText(array $expansion): bool
    {
        if ([] === $expansion['branches']) {
            return false;
        }
        foreach ($expansion['branches'] as $branch) {
            if (null === $this->extractStaticTextFromRawParts($branch['parts'])) {
                return false;
            }
        }

        return true;
    }

    /**
     * @param list<TagPart> $parts
     */
    private function extractStaticTextFromRawParts(array $parts): ?string
    {
        $text = '';
        foreach ($parts as $part) {
            if ('text' !== $part['kind']) {
                return null;
            }
            $text .= $part['text'];
        }

        return $text;
    }

    /**
     * @param list<TagPart> $parts
     * @return list<TagPart>
     */
    private function coalesceTagParts(array $parts): array
    {
        /** @var list<TagPart> $out */
        $out = [];
        $textBuf = '';
        foreach ($parts as $part) {
            if ('text' === $part['kind']) {
                $textBuf .= $part['text'];
                continue;
            }
            if ('' !== $textBuf) {
                $out[] = ['kind' => 'text', 'text' => $textBuf];
                $textBuf = '';
            }
            $out[] = $part;
        }
        if ('' !== $textBuf) {
            $out[] = ['kind' => 'text', 'text' => $textBuf];
        }

        return $out;
    }

    /**
     * @param list<TagPart> $parts
     */
    private function rawPartsContainText(array $parts): bool
    {
        foreach ($parts as $part) {
            if ('text' === $part['kind'] && '' !== $part['text']) {
                return true;
            }
        }

        return false;
    }

    /**
     * Feed a mixed sequence of text chunks and expression parts (expanded from a `|raw` output) into
     * the HTML tag scanner and POST-form / CSRF validator.
     *
     * @param list<TagPart> $parts
     * @param OpenTag|null $openTag
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param list<string> $problems
     */
    private function consumeHtmlParts(
        array $parts,
        int $line,
        ?array &$openTag,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        array &$formStack,
        int &$checked,
        array &$problems,
    ): void {
        $coalesced = $this->coalesceTagParts($parts);
        $count = \count($coalesced);
        for ($i = 0; $i < $count; ++$i) {
            $part = $coalesced[$i];
            if ('text' === $part['kind']) {
                $this->consumeHtmlText($part['text'], $line, $openTag, $templatePath, $versionBindings, $assumptions, $formStack, $checked, $problems);
                if (
                    null === $openTag
                    && $i + 1 < $count
                    && 'text' !== $coalesced[$i + 1]['kind']
                    && 1 === preg_match('/<\/?[a-zA-Z]*\z/', $part['text'])
                ) {
                    $problems[] = \sprintf(
                        '%s:%d: dynamic HTML tag name inside |raw output cannot be verified safe',
                        $templatePath,
                        $line,
                    );
                }
                continue;
            }
            if (null !== $openTag) {
                $openTag['parts'][] = $part;
            }
        }
    }

    /**
     * Verify every CSRF token `<input>` sits inside an enclosing guarded POST `<form>` (never outside
     * `<form>`, never inside a GET form, and never outside the `IfNode` guard protecting the form's
     * same-origin-sanitized action).
     *
     * @param list<InlineBranch> $combinations
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<FormContext> $formStack
     * @param list<string> $problems
     */
    private function validateCsrfInputCombinations(
        array $combinations,
        int $line,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        array $formStack,
        array &$problems,
    ): void {
        $enclosingForm = [] !== $formStack ? $formStack[\count($formStack) - 1] : null;
        /** @var array<string, true> $seenProblems */
        $seenProblems = [];

        $recordProblem = static function (string $problem) use (&$seenProblems, &$problems): void {
            if (!isset($seenProblems[$problem])) {
                $seenProblems[$problem] = true;
                $problems[] = $problem;
            }
        };

        foreach ($combinations as $combo) {
            if (!$this->isCsrfTokenInput($combo)) {
                continue;
            }

            if (null === $enclosingForm || !$enclosingForm['isPostCapable'] || !$enclosingForm['unconditionallyOpen']) {
                $recordProblem(\sprintf(
                    '%s:%d: CSRF token <input> must sit inside an enclosing guarded POST <form> (and its enclosing Twig IfNode branch)',
                    $templatePath,
                    $line,
                ));
                continue;
            }

            if (isset($combo['attributes']['form'])) {
                $matchesEnclosing = false;
                if (null !== $enclosingForm['id'] && 1 === \count($combo['attributes']['form'])) {
                    $rawTarget = $this->staticAttributeValue($combo['attributes']['form'][0]);
                    if (null !== $rawTarget && trim(html_entity_decode($rawTarget, \ENT_QUOTES | \ENT_HTML5, 'UTF-8')) === $enclosingForm['id']) {
                        $matchesEnclosing = true;
                    }
                }
                if (!$matchesEnclosing) {
                    $recordProblem(\sprintf(
                        '%s:%d: CSRF token <input> targeting an external form must sit directly inside its guarded POST <form>',
                        $templatePath,
                        $line,
                    ));
                    continue;
                }
            }

            if ($enclosingForm['hasActionProblems']) {
                continue;
            }

            $comboAssumptions = array_merge($assumptions, $combo['assumptions']);
            foreach ($enclosingForm['postActionVariants'] as $variant) {
                $variantAssumptions = array_merge($comboAssumptions, $variant['inlineAssumptions']);
                /** @var list<string> $variantProblems */
                $variantProblems = [];
                $this->validatePostActions(
                    $variant['actions'],
                    $line,
                    \sprintf('CSRF token <input> (enclosing POST <form> at line %d)', $enclosingForm['line']),
                    'action',
                    $templatePath,
                    $versionBindings,
                    $variantAssumptions,
                    $variantProblems,
                );
                foreach ($variantProblems as $problem) {
                    $recordProblem($problem);
                }
            }
        }
    }

    /**
     * @param InlineBranch $combo
     */
    private function isCsrfTokenInput(array $combo): bool
    {
        foreach ($combo['attributes']['data-controller'] ?? [] as $controllerParts) {
            $rawCtrl = $this->staticAttributeValue($controllerParts);
            if (null !== $rawCtrl) {
                $decoded = html_entity_decode($rawCtrl, \ENT_QUOTES | \ENT_HTML5, 'UTF-8');
                if (1 === preg_match('/(?:^|\s)csrf-protection(?:\s|$)/i', $decoded)) {
                    return true;
                }
            }
        }

        foreach ($combo['attributes']['value'] ?? [] as $valueParts) {
            if ($this->partsContainFunctionCall($valueParts, 'csrf_token')) {
                return true;
            }
        }

        $isHidden = false;
        foreach ($combo['attributes']['type'] ?? [] as $typeParts) {
            $rawType = $this->staticAttributeValue($typeParts);
            if (null !== $rawType && 'hidden' === strtolower(trim(html_entity_decode($rawType, \ENT_QUOTES | \ENT_HTML5, 'UTF-8')))) {
                $isHidden = true;
                break;
            }
        }
        if (!$isHidden) {
            return false;
        }

        foreach ($combo['attributes']['name'] ?? [] as $nameParts) {
            $rawName = $this->staticAttributeValue($nameParts);
            if (null !== $rawName) {
                $decoded = strtolower(trim(html_entity_decode($rawName, \ENT_QUOTES | \ENT_HTML5, 'UTF-8')));
                if (\in_array($decoded, ['_token', '_csrf_token', 'csrf_token', 'authenticity_token'], true)) {
                    return true;
                }
            }
            if ($this->partsMentionCsrfOrTokenIdentifier($nameParts)) {
                return true;
            }
        }

        foreach ($combo['attributes']['value'] ?? [] as $valueParts) {
            if ($this->partsMentionCsrfOrTokenIdentifier($valueParts)) {
                return true;
            }
        }

        return false;
    }

    /**
     * @param list<TagPart> $parts
     */
    private function partsContainFunctionCall(array $parts, string $functionName): bool
    {
        foreach ($parts as $part) {
            if ('expr' === $part['kind'] && $this->nodeContainsFunctionCall($part['node'], $functionName)) {
                return true;
            }
        }

        return false;
    }

    private function nodeContainsFunctionCall(Node $node, string $functionName): bool
    {
        if ($node instanceof FunctionExpression && $functionName === (string) $node->getAttribute('name')) {
            return true;
        }
        foreach ($node as $child) {
            if ($this->nodeContainsFunctionCall($child, $functionName)) {
                return true;
            }
        }

        return false;
    }

    /**
     * @param list<TagPart> $parts
     */
    private function partsMentionCsrfOrTokenIdentifier(array $parts): bool
    {
        foreach ($parts as $part) {
            if ('expr' === $part['kind'] && $this->nodeMentionsCsrfOrTokenIdentifier($part['node'])) {
                return true;
            }
        }

        return false;
    }

    private function nodeMentionsCsrfOrTokenIdentifier(Node $node): bool
    {
        if ($node instanceof ContextVariable || $node instanceof NameExpression) {
            $name = (string) $node->getAttribute('name');
            if (1 === preg_match('/(?:^|_)(?:csrf|token)(?:$|_)|(?:Csrf|Token)(?:Name)?$/', $name)) {
                return true;
            }
        }
        if ($node instanceof GetAttrExpression && $node->hasNode('attribute')) {
            $attr = $node->getNode('attribute');
            if ($attr instanceof ConstantExpression && \is_string($attr->getAttribute('value'))) {
                if (1 === preg_match('/(?:^|_)(?:csrf|token)(?:$|_)|(?:Csrf|Token)(?:Name)?$/', $attr->getAttribute('value'))) {
                    return true;
                }
            }
        }
        foreach ($node as $child) {
            if ($this->nodeMentionsCsrfOrTokenIdentifier($child)) {
                return true;
            }
        }

        return false;
    }

    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     */
    private function scanComponentNodeForIcons(
        ComponentNode $node,
        string $templatePath,
        array $versions,
        array $versionBindings,
        array $assumptions,
        int &$checked,
        array &$problems,
    ): void {
        $compExpr = $node->getNode('component');
        $resolved = $this->resolveComponentNameExpression($compExpr, $versions, $versionBindings, $assumptions);
        $propsNode = $node->hasNode('props') ? $node->getNode('props') : null;
        $audited = false;

        if (\in_array('ux:icon', $resolved['names'], true)) {
            ++$checked;
            $audited = true;
            $this->auditComponentIconProps($propsNode, $node->getTemplateLine(), $templatePath, $versions, $versionBindings, $assumptions, $problems);
        }
        if ($resolved['unresolved']) {
            if (!$audited) {
                ++$checked;
            }
            $problems[] = \sprintf(
                '%s:%d: dynamic component name cannot be statically verified not to render ux:icon (%s)',
                $templatePath,
                $node->getTemplateLine(),
                $resolved['reason'] ?? 'unresolvable expression',
            );
        }

        if ($node->hasNode('props')) {
            $this->scanExpressionForIcons($node->getNode('props'), $templatePath, $versions, $versionBindings, $assumptions, $checked, $problems);
        }
    }

    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     */
    private function scanExpressionForIcons(
        Node $node,
        string $templatePath,
        array $versions,
        array $versionBindings,
        array $assumptions,
        int &$checked,
        array &$problems,
    ): void {
        if ($node instanceof FunctionExpression) {
            $fnName = (string) $node->getAttribute('name');
            $args = $node->getNode('arguments');
            if ('ux_icon' === $fnName) {
                ++$checked;
                $nameExpr = $args->hasNode('0')
                    ? $args->getNode('0')
                    : ($args->hasNode('name') ? $args->getNode('name') : null);
                $this->validateIconExpression($nameExpr, $node->getTemplateLine(), $templatePath, $versions, $versionBindings, $assumptions, $problems);
            } elseif ('component' === $fnName) {
                $compArg = $args->hasNode('0')
                    ? $args->getNode('0')
                    : ($args->hasNode('name') ? $args->getNode('name') : null);
                $propsNode = $args->hasNode('1')
                    ? $args->getNode('1')
                    : ($args->hasNode('props') ? $args->getNode('props') : null);
                if (null === $compArg) {
                    ++$checked;
                    $problems[] = \sprintf(
                        '%s:%d: dynamic component() call without a component name cannot be verified not to render ux:icon',
                        $templatePath,
                        $node->getTemplateLine(),
                    );
                } else {
                    $resolved = $this->resolveComponentNameExpression($compArg, $versions, $versionBindings, $assumptions);
                    $audited = false;
                    if (\in_array('ux:icon', $resolved['names'], true)) {
                        ++$checked;
                        $audited = true;
                        $this->auditComponentIconProps($propsNode, $node->getTemplateLine(), $templatePath, $versions, $versionBindings, $assumptions, $problems);
                    }
                    if ($resolved['unresolved']) {
                        if (!$audited) {
                            ++$checked;
                        }
                        $problems[] = \sprintf(
                            '%s:%d: dynamic component() name cannot be statically verified not to render ux:icon (%s)',
                            $templatePath,
                            $node->getTemplateLine(),
                            $resolved['reason'] ?? 'unresolvable expression',
                        );
                    }
                }
            }
        }

        foreach ($node as $child) {
            $this->scanExpressionForIcons($child, $templatePath, $versions, $versionBindings, $assumptions, $checked, $problems);
        }
    }

    /**
     * Audit the `name` prop passed to a `<twig:ux:icon>` or `component('ux:icon', ...)` invocation,
     * supporting both inline array literals and SSA variables holding static prop maps.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     */
    private function auditComponentIconProps(
        ?Node $propsNode,
        int $line,
        string $templatePath,
        array $versions,
        array $versionBindings,
        array $assumptions,
        array &$problems,
    ): void {
        $resolvedProps = $this->resolveNamedPropExpressions($propsNode, 'name', $versions, $versionBindings);
        if (null === $resolvedProps) {
            $this->validateIconExpression(null, $line, $templatePath, $versions, $versionBindings, $assumptions, $problems);

            return;
        }
        foreach ($resolvedProps as $propInfo) {
            $this->validateIconExpression($propInfo['expr'], $line, $templatePath, $propInfo['versions'], $versionBindings, $assumptions, $problems);
        }
    }

    /**
     * Extract all reachable expressions for a named prop from a static array literal or SSA variable
     * holding static arrays; returns null when the props expression cannot be resolved statically.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @return list<array{expr: ?Node, versions: VersionMap}>|null
     */
    private function resolveNamedPropExpressions(?Node $propsNode, string $propName, array $versions, array $versionBindings): ?array
    {
        if (null === $propsNode) {
            return null;
        }

        $arrays = $this->resolveStaticArrays($propsNode, $versions, $versionBindings);
        if ([] === $arrays) {
            return null;
        }

        /** @var list<array{expr: ?Node, versions: VersionMap}> $out */
        $out = [];
        foreach ($arrays as $arrayInfo) {
            $found = null;
            foreach ($arrayInfo['array']->getKeyValuePairs() as $pair) {
                $key = $pair['key'];
                if ($key instanceof ConstantExpression && $propName === $key->getAttribute('value')) {
                    $found = $pair['value'];
                    break;
                }
            }
            $out[] = ['expr' => $found, 'versions' => $arrayInfo['versions']];
        }

        return $out;
    }

    /**
     * Resolve component names from a `<twig:...>` `ComponentNode` for dependency auditing.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     */
    private function scanComponentNodeForDeps(
        ComponentNode $node,
        array $versions,
        array $versionBindings,
        array $assumptions,
    ): void {
        $resolved = $this->resolveComponentNameExpression($node->getNode('component'), $versions, $versionBindings, $assumptions);
        $this->recordResolvedComponentDeps($resolved, $node->getTemplateLine(), true);

        if ($node->hasNode('props')) {
            $this->scanExpressionForComponentDeps($node->getNode('props'), $versions, $versionBindings, $assumptions);
        }
    }

    /**
     * Resolve component names from any `component(...)` calls inside an expression for dependency auditing.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     */
    private function scanExpressionForComponentDeps(
        Node $node,
        array $versions,
        array $versionBindings,
        array $assumptions,
    ): void {
        if ($node instanceof FunctionExpression && 'component' === (string) $node->getAttribute('name')) {
            $args = $node->getNode('arguments');
            $compArg = $args->hasNode('0')
                ? $args->getNode('0')
                : ($args->hasNode('name') ? $args->getNode('name') : null);
            if (null === $compArg) {
                $this->recordUnresolvedComponentDep($node->getTemplateLine(), 'component() called without a name argument');
            } else {
                $resolved = $this->resolveComponentNameExpression($compArg, $versions, $versionBindings, $assumptions);
                $this->recordResolvedComponentDeps($resolved, $node->getTemplateLine(), false);
            }
        }

        foreach ($node as $child) {
            $this->scanExpressionForComponentDeps($child, $versions, $versionBindings, $assumptions);
        }
    }

    /**
     * @param ComponentNameResolution $resolved
     */
    private function recordResolvedComponentDeps(array $resolved, int $line, bool $filterHtmlLikeNames): void
    {
        foreach ($resolved['names'] as $compName) {
            if ('' === $compName) {
                continue;
            }
            if (!$filterHtmlLikeNames || 'ux:icon' === $compName || ctype_upper($compName[0])) {
                $this->depComponents[$compName] = true;
            }
        }
        if ($resolved['unresolved']) {
            $this->recordUnresolvedComponentDep($line, $resolved['reason'] ?? 'unresolvable expression');
        }
    }

    private function recordUnresolvedComponentDep(int $line, string $reason): void
    {
        $key = $line.'|'.$reason;
        $this->depUnresolvedComponents[$key] = [
            'line' => $line,
            'reason' => $reason,
        ];
    }

    /**
     * Statically resolve all reachable component names from a Twig expression (constants, conditionals,
     * Elvis `a ?: b`, null coalescing `a ?? b`, `|default`, static lookup maps, and SSA variables).
     * Reports `unresolved: true` whenever any reachable path is dynamic, unbound, opaque, or invalid.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param array<string, true> $visitedKeys
     * @return ComponentNameResolution
     */
    private function resolveComponentNameExpression(
        Node $expr,
        array $versions,
        array $versionBindings,
        array $assumptions,
        bool $nonNullGuarded = false,
        array $visitedKeys = [],
    ): array {
        $expr = $this->unwrapAutoEscape($expr);

        if ($expr instanceof ConstantExpression) {
            $value = $expr->getAttribute('value');
            if ((null === $value || '' === $value) && $nonNullGuarded) {
                return ['names' => [], 'unresolved' => false, 'reason' => null];
            }
            if (\is_string($value) && '' !== trim($value)) {
                return ['names' => [$value], 'unresolved' => false, 'reason' => null];
            }

            return [
                'names' => [],
                'unresolved' => true,
                'reason' => \sprintf('non-string or empty component name (%s)', json_encode($value)),
            ];
        }

        if ($expr instanceof ConditionalTernary) {
            $left = $this->resolveComponentNameExpression(
                $expr->hasNode('left') ? $expr->getNode('left') : $expr->getNode('test'),
                $versions,
                $versionBindings,
                $assumptions,
                $nonNullGuarded,
                $visitedKeys,
            );
            $right = $expr->hasNode('right')
                ? $this->resolveComponentNameExpression($expr->getNode('right'), $versions, $versionBindings, $assumptions, $nonNullGuarded, $visitedKeys)
                : ['names' => [], 'unresolved' => true, 'reason' => 'ternary component name missing false branch'];

            return $this->mergeComponentNameResolutions($left, $right);
        }

        if ($expr instanceof ConditionalExpression) {
            $left = $this->resolveComponentNameExpression(
                $expr->hasNode('expr2') ? $expr->getNode('expr2') : $expr->getNode('expr1'),
                $versions,
                $versionBindings,
                $assumptions,
                $nonNullGuarded,
                $visitedKeys,
            );
            $right = $expr->hasNode('expr3')
                ? $this->resolveComponentNameExpression($expr->getNode('expr3'), $versions, $versionBindings, $assumptions, $nonNullGuarded, $visitedKeys)
                : ['names' => [], 'unresolved' => true, 'reason' => 'conditional component name missing false branch'];

            return $this->mergeComponentNameResolutions($left, $right);
        }

        if ($expr instanceof ElvisBinary) {
            $left = $this->resolveComponentNameExpression($expr->getNode('left'), $versions, $versionBindings, $assumptions, true, $visitedKeys);
            $right = $this->resolveComponentNameExpression($expr->getNode('right'), $versions, $versionBindings, $assumptions, $nonNullGuarded, $visitedKeys);

            return $this->mergeComponentNameResolutions($left, $right);
        }

        if ($expr instanceof NullCoalesceBinary) {
            $left = $this->resolveComponentNameExpression($expr->getNode('left'), $versions, $versionBindings, $assumptions, true, $visitedKeys);
            $right = $this->resolveComponentNameExpression($expr->getNode('right'), $versions, $versionBindings, $assumptions, $nonNullGuarded, $visitedKeys);

            return $this->mergeComponentNameResolutions($left, $right);
        }

        if ($expr instanceof DefaultFilter) {
            return $this->resolveComponentNameExpression($expr->getNode('node'), $versions, $versionBindings, $assumptions, $nonNullGuarded, $visitedKeys);
        }

        if ($expr instanceof FilterExpression) {
            $filterName = $this->filterName($expr);
            if ('default' === $filterName) {
                $left = $this->resolveComponentNameExpression($expr->getNode('node'), $versions, $versionBindings, $assumptions, true, $visitedKeys);
                $args = $expr->getNode('arguments');
                $defaultArg = $args->hasNode('0')
                    ? $args->getNode('0')
                    : ($args->hasNode('default') ? $args->getNode('default') : null);
                $right = null !== $defaultArg
                    ? $this->resolveComponentNameExpression($defaultArg, $versions, $versionBindings, $assumptions, $nonNullGuarded, $visitedKeys)
                    : ['names' => [], 'unresolved' => true, 'reason' => 'component name |default without fallback value'];

                return $this->mergeComponentNameResolutions($left, $right);
            }

            return [
                'names' => [],
                'unresolved' => true,
                'reason' => \sprintf('component name transformed by filter "|%s"', '' !== $filterName ? $filterName : 'unknown'),
            ];
        }

        if ($expr instanceof GetAttrExpression) {
            $arrays = $this->resolveStaticArrays($expr->getNode('node'), $versions, $versionBindings, $visitedKeys);
            if ([] === $arrays) {
                return [
                    'names' => [],
                    'unresolved' => true,
                    'reason' => 'component lookup target is not a statically verifiable map',
                ];
            }
            /** @var ComponentNameResolution $acc */
            $acc = ['names' => [], 'unresolved' => false, 'reason' => null];
            foreach ($arrays as $arrayInfo) {
                $pairs = $arrayInfo['array']->getKeyValuePairs();
                if ([] === $pairs) {
                    $acc = $this->mergeComponentNameResolutions($acc, [
                        'names' => [],
                        'unresolved' => true,
                        'reason' => 'component lookup map is empty',
                    ]);
                    continue;
                }
                foreach ($pairs as $pair) {
                    $sub = $this->resolveComponentNameExpression(
                        $pair['value'],
                        $arrayInfo['versions'],
                        $versionBindings,
                        $assumptions,
                        $nonNullGuarded,
                        $visitedKeys,
                    );
                    $acc = $this->mergeComponentNameResolutions($acc, $sub);
                }
            }

            return $acc;
        }

        $varName = $this->variableName($expr);
        if (null !== $varName) {
            $key = $this->varKey($varName, $versions);
            $guarded = $nonNullGuarded || $this->isVariableGuarded(
                $this->canonicalVarKey($key, $versionBindings),
                $assumptions,
                $versionBindings,
            );

            return $this->resolveComponentNameVariableKey($key, $varName, $versionBindings, $assumptions, $guarded, $visitedKeys);
        }

        return [
            'names' => [],
            'unresolved' => true,
            'reason' => \sprintf('dynamic component name expression (%s)', $expr::class),
        ];
    }

    /**
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param array<string, true> $visitedKeys
     * @return ComponentNameResolution
     */
    private function resolveComponentNameVariableKey(
        string $key,
        string $varName,
        array $versionBindings,
        array $assumptions,
        bool $nonNullGuarded,
        array $visitedKeys,
    ): array {
        if (!isset($versionBindings[$key])) {
            return [
                'names' => [],
                'unresolved' => true,
                'reason' => \sprintf('unbound variable "%s"', $varName),
            ];
        }
        if (isset($visitedKeys[$key])) {
            return ['names' => [], 'unresolved' => false, 'reason' => null];
        }

        $visitedKeys[$key] = true;
        $binding = $versionBindings[$key];

        if ('expr' === $binding['kind']) {
            return $this->resolveComponentNameExpression(
                $binding['expr'],
                $binding['versions'],
                $versionBindings,
                $assumptions,
                $nonNullGuarded,
                $visitedKeys,
            );
        }

        if ('phi' === $binding['kind']) {
            if ([] === $binding['keys']) {
                return [
                    'names' => [],
                    'unresolved' => true,
                    'reason' => \sprintf('variable "%s" has no statically verifiable component name', $varName),
                ];
            }
            /** @var ComponentNameResolution $acc */
            $acc = ['names' => [], 'unresolved' => false, 'reason' => null];
            foreach ($binding['keys'] as $branchKey) {
                $sub = $this->resolveComponentNameVariableKey($branchKey, $varName, $versionBindings, $assumptions, $nonNullGuarded, $visitedKeys);
                $acc = $this->mergeComponentNameResolutions($acc, $sub);
            }

            return $acc;
        }

        return [
            'names' => [],
            'unresolved' => true,
            'reason' => \sprintf('opaque variable "%s"', $varName),
        ];
    }

    /**
     * @param ComponentNameResolution $left
     * @param ComponentNameResolution $right
     * @return ComponentNameResolution
     */
    private function mergeComponentNameResolutions(array $left, array $right): array
    {
        return [
            'names' => $this->mergeUniqueStrings($left['names'], $right['names']),
            'unresolved' => $left['unresolved'] || $right['unresolved'],
            'reason' => $left['reason'] ?? $right['reason'],
        ];
    }

    /**
     * Validate that every reachable value of an icon name expression is a full `lucide:*` string
     * literal so `ux:icons:lock` discovers it statically.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     * @param array<string, true> $visitedKeys
     */
    private function validateIconExpression(
        ?Node $expr,
        int $line,
        string $templatePath,
        array $versions,
        array $versionBindings,
        array $assumptions,
        array &$problems,
        bool $nonNullGuarded = false,
        array $visitedKeys = [],
    ): void {
        if (null === $expr) {
            $problems[] = \sprintf('%s:%d: icon without a name', $templatePath, $line);

            return;
        }

        $expr = $this->unwrapAutoEscape($expr);

        if ($expr instanceof ConstantExpression) {
            $value = $expr->getAttribute('value');
            if (null === $value && $nonNullGuarded) {
                return;
            }
            if ('' === $value) {
                $problems[] = \sprintf('%s:%d: icon without a name', $templatePath, $line);

                return;
            }
            if (!\is_string($value)) {
                $problems[] = \sprintf('%s:%d: icon not a lucide: name written in full (%s)', $templatePath, $line, json_encode($value));

                return;
            }
            if (1 !== preg_match('/^lucide:[a-z0-9]+(?:-[a-z0-9]+)*\z/', $value)) {
                $problems[] = \sprintf('%s:%d: icon not a lucide: name written in full (%s)', $templatePath, $line, $value);
            }

            return;
        }

        if ($expr instanceof ConcatBinary) {
            $problems[] = \sprintf('%s:%d: icon name built from parts, ux:icons:lock misses it', $templatePath, $line);

            return;
        }

        if ($expr instanceof ElvisBinary) {
            // Elvis `a ?: b`: inspect BOTH truthy operand `a` (`left`) and fallback `b` (`right`).
            $this->validateIconExpression($expr->getNode('left'), $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, true, $visitedKeys);
            $this->validateIconExpression($expr->getNode('right'), $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);

            return;
        }

        if ($expr instanceof ConditionalTernary) {
            $trueBranch = $expr->hasNode('left') ? $expr->getNode('left') : $expr->getNode('test');
            $falseBranch = $expr->hasNode('right') ? $expr->getNode('right') : null;
            $this->validateIconExpression($trueBranch, $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);
            $this->validateIconExpression($falseBranch, $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);

            return;
        }

        if ($expr instanceof ConditionalExpression) {
            $trueBranch = $expr->hasNode('expr2') ? $expr->getNode('expr2') : $expr->getNode('expr1');
            $falseBranch = $expr->hasNode('expr3') ? $expr->getNode('expr3') : null;
            $this->validateIconExpression($trueBranch, $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);
            $this->validateIconExpression($falseBranch, $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);

            return;
        }

        if ($expr instanceof NullCoalesceBinary) {
            $this->validateIconExpression($expr->getNode('left'), $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, true, $visitedKeys);
            $this->validateIconExpression($expr->getNode('right'), $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);

            return;
        }

        if ($expr instanceof DefaultFilter) {
            $this->validateIconExpression($expr->getNode('node'), $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);

            return;
        }

        if ($expr instanceof FilterExpression) {
            $filterName = $this->filterName($expr);
            if ('default' === $filterName) {
                $this->validateIconExpression($expr->getNode('node'), $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, true, $visitedKeys);
                $args = $expr->getNode('arguments');
                $defaultArg = $args->hasNode('0')
                    ? $args->getNode('0')
                    : ($args->hasNode('default') ? $args->getNode('default') : null);
                $this->validateIconExpression($defaultArg, $line, $templatePath, $versions, $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);

                return;
            }
            $problems[] = \sprintf('%s:%d: icon name changed by filter "|%s", ux:icons:lock misses it', $templatePath, $line, $filterName);

            return;
        }

        if ($expr instanceof GetAttrExpression) {
            $arrays = $this->resolveStaticArrays($expr->getNode('node'), $versions, $versionBindings, $visitedKeys);
            if ([] === $arrays) {
                $problems[] = \sprintf('%s:%d: icon lookup target is not a statically verifiable map of lucide: names', $templatePath, $line);

                return;
            }
            foreach ($arrays as $arrayInfo) {
                $pairs = $arrayInfo['array']->getKeyValuePairs();
                if ([] === $pairs) {
                    $problems[] = \sprintf('%s:%d: icon lookup map is empty', $templatePath, $line);
                    continue;
                }
                foreach ($pairs as $pair) {
                    $this->validateIconExpression(
                        $pair['value'],
                        $line,
                        $templatePath,
                        $arrayInfo['versions'],
                        $versionBindings,
                        $assumptions,
                        $problems,
                        $nonNullGuarded,
                        $visitedKeys,
                    );
                }
            }

            return;
        }

        $varName = $this->variableName($expr);
        if (null !== $varName) {
            $key = $this->varKey($varName, $versions);
            $guarded = $nonNullGuarded || $this->isVariableGuarded(
                $this->canonicalVarKey($key, $versionBindings),
                $assumptions,
                $versionBindings,
            );
            $this->validateIconVariableKey($key, $varName, $line, $templatePath, $versionBindings, $assumptions, $problems, $guarded, $visitedKeys);

            return;
        }

        $problems[] = \sprintf('%s:%d: icon name expression (%s) is not statically verifiable as a lucide: icon', $templatePath, $line, $expr::class);
    }

    /**
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     * @param array<string, true> $visitedKeys
     */
    private function validateIconVariableKey(
        string $key,
        string $varName,
        int $line,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        array &$problems,
        bool $nonNullGuarded,
        array $visitedKeys,
    ): void {
        if (!isset($versionBindings[$key])) {
            $problems[] = \sprintf('%s:%d: icon name from unbound variable "%s" without statically verifiable lucide: literals', $templatePath, $line, $varName);

            return;
        }
        if (isset($visitedKeys[$key])) {
            return;
        }

        $visitedKeys[$key] = true;
        $binding = $versionBindings[$key];

        if ('expr' === $binding['kind']) {
            $this->validateIconExpression($binding['expr'], $line, $templatePath, $binding['versions'], $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);

            return;
        }

        if ('phi' === $binding['kind']) {
            if ([] === $binding['keys']) {
                $problems[] = \sprintf('%s:%d: icon variable "%s" has no statically verifiable lucide: literals', $templatePath, $line, $varName);

                return;
            }
            foreach ($binding['keys'] as $branchKey) {
                $this->validateIconVariableKey($branchKey, $varName, $line, $templatePath, $versionBindings, $assumptions, $problems, $nonNullGuarded, $visitedKeys);
            }

            return;
        }

        $problems[] = \sprintf('%s:%d: icon variable "%s" has an opaque value without statically verifiable lucide: literals', $templatePath, $line, $varName);
    }

    /**
     * Resolve an expression to one or more static `ArrayExpression` definitions (returns empty if any
     * reachable branch is non-array or opaque).
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     * @return list<array{array: ArrayExpression, versions: VersionMap}>
     */
    private function resolveStaticArrays(
        Node $node,
        array $versions,
        array $versionBindings,
        array $visitedKeys = [],
    ): array {
        $node = $this->unwrapAutoEscape($node);
        if ($node instanceof ArrayExpression) {
            if ($this->arrayContainsSpread($node)) {
                return [];
            }

            return [['array' => $node, 'versions' => $versions]];
        }

        $varName = $this->variableName($node);
        if (null === $varName) {
            return [];
        }

        return $this->resolveStaticArraysFromKey($this->varKey($varName, $versions), $versionBindings, $visitedKeys);
    }

    private function arrayContainsSpread(ArrayExpression $array): bool
    {
        foreach ($array->getKeyValuePairs() as $pair) {
            if ($pair['value'] instanceof SpreadUnary) {
                return true;
            }
        }

        return false;
    }

    /**
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     * @return list<array{array: ArrayExpression, versions: VersionMap}>
     */
    private function resolveStaticArraysFromKey(string $key, array $versionBindings, array $visitedKeys): array
    {
        if (!isset($versionBindings[$key]) || isset($visitedKeys[$key])) {
            return [];
        }
        $visitedKeys[$key] = true;
        $binding = $versionBindings[$key];

        if ('expr' === $binding['kind']) {
            return $this->resolveStaticArrays($binding['expr'], $binding['versions'], $versionBindings, $visitedKeys);
        }

        if ('phi' === $binding['kind']) {
            if ([] === $binding['keys']) {
                return [];
            }
            /** @var list<array{array: ArrayExpression, versions: VersionMap}> $out */
            $out = [];
            foreach ($binding['keys'] as $branchKey) {
                $sub = $this->resolveStaticArraysFromKey($branchKey, $versionBindings, $visitedKeys);
                if ([] === $sub) {
                    return [];
                }
                foreach ($sub as $item) {
                    $out[] = $item;
                }
            }

            return $out;
        }

        return [];
    }

    /**
     * @param array<string, true> $extends
     * @param array<string, true> $uses
     * @param array<string, true> $embeds
     */
    private function collectModuleHeaderDependencies(
        ModuleNode $module,
        array &$extends,
        array &$uses,
        bool $isEmbed,
        array &$embeds,
    ): void {
        if ($module->hasNode('parent')) {
            foreach ($this->extractStringLiterals($module->getNode('parent')) as $lit) {
                if ($isEmbed) {
                    $embeds[$lit] = true;
                } else {
                    $extends[$lit] = true;
                }
            }
        }

        foreach ($module->getNode('traits') as $trait) {
            if ($trait->hasNode('template')) {
                foreach ($this->extractStringLiterals($trait->getNode('template')) as $lit) {
                    $uses[$lit] = true;
                }
            }
        }
    }

    /**
     * @param array<string, true> $functions
     * @param array<string, true> $filters
     * @param array<string, true> $extends
     * @param array<string, true> $uses
     * @param array<string, true> $embeds
     * @param array<string, true> $formThemes
     * @param array<string, IncludeRef> $includesByKey
     * @param array<int|string, true> $embedIndices
     */
    private function walkDependencyNode(
        Node $node,
        array &$functions,
        array &$filters,
        bool &$hasProps,
        array &$extends,
        array &$uses,
        array &$embeds,
        array &$formThemes,
        array &$includesByKey,
        array &$embedIndices,
    ): void {
        if ($node instanceof PropsNode) {
            $hasProps = true;
        } elseif ($node instanceof FunctionExpression) {
            $fnName = (string) $node->getAttribute('name');
            $functions[$fnName] = true;
            $args = $node->getNode('arguments');
            if ('include' === $fnName && $args->hasNode('0')) {
                $ignoreMissing = $this->isIncludeFunctionIgnoreMissing($args);
                foreach ($this->extractStringLiterals($args->getNode('0')) as $lit) {
                    $key = $lit.'|'.($ignoreMissing ? '1' : '0');
                    $includesByKey[$key] = ['template' => $lit, 'ignoreMissing' => $ignoreMissing];
                }
            }
        } elseif ($node instanceof FilterExpression) {
            $isAutoEscape = $node instanceof EscapeFilter
                && $node->hasAttribute('template_escaper')
                && (bool) $node->getAttribute('template_escaper');
            if (!$isAutoEscape) {
                $filterName = $this->filterName($node);
                if ('' !== $filterName) {
                    $filters[$filterName] = true;
                }
            }
        } elseif ($node instanceof EmbedNode) {
            if ($node->hasAttribute('index')) {
                $idx = $node->getAttribute('index');
                if (\is_int($idx) || \is_string($idx)) {
                    $embedIndices[$idx] = true;
                }
            }
        } elseif ($node instanceof IncludeNode) {
            $ignoreMissing = $node->hasAttribute('ignore_missing') && (bool) $node->getAttribute('ignore_missing');
            foreach ($this->extractStringLiterals($node->getNode('expr')) as $lit) {
                $key = $lit.'|'.($ignoreMissing ? '1' : '0');
                $includesByKey[$key] = ['template' => $lit, 'ignoreMissing' => $ignoreMissing];
            }
        } elseif ($node instanceof FormThemeNode) {
            foreach ($this->extractStringLiterals($node->getNode('resources')) as $lit) {
                $formThemes[$lit] = true;
            }
        }

        foreach ($node as $child) {
            $this->walkDependencyNode(
                $child,
                $functions,
                $filters,
                $hasProps,
                $extends,
                $uses,
                $embeds,
                $formThemes,
                $includesByKey,
                $embedIndices,
            );
        }

        if ($node instanceof ModuleNode) {
            foreach ($this->embeddedTemplates($node) as $subModule) {
                if ($subModule->hasAttribute('index')) {
                    $subIdx = $subModule->getAttribute('index');
                    if ((\is_int($subIdx) || \is_string($subIdx)) && isset($embedIndices[$subIdx])) {
                        $this->collectModuleHeaderDependencies($subModule, $extends, $uses, true, $embeds);
                    }
                }
                $this->walkDependencyNode(
                    $subModule,
                    $functions,
                    $filters,
                    $hasProps,
                    $extends,
                    $uses,
                    $embeds,
                    $formThemes,
                    $includesByKey,
                    $embedIndices,
                );
            }
        }
    }

    /**
     * @return list<string>
     */
    private function extractStringLiterals(Node $node): array
    {
        $node = $this->unwrapAutoEscape($node);
        if ($node instanceof ConstantExpression && \is_string($node->getAttribute('value'))) {
            return [$node->getAttribute('value')];
        }
        if ($node instanceof ArrayExpression) {
            $out = [];
            foreach ($node->getKeyValuePairs() as $pair) {
                $val = $pair['value'];
                if ($val instanceof ConstantExpression && \is_string($val->getAttribute('value'))) {
                    $out[] = $val->getAttribute('value');
                }
            }

            return $out;
        }

        return [];
    }

    private function isIncludeFunctionIgnoreMissing(Node $arguments): bool
    {
        $flagNode = $arguments->hasNode('ignore_missing')
            ? $arguments->getNode('ignore_missing')
            : ($arguments->hasNode('3') ? $arguments->getNode('3') : null);

        return $flagNode instanceof ConstantExpression && true === $flagNode->getAttribute('value');
    }
}
