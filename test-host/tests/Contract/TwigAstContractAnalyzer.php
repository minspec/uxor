<?php

declare(strict_types=1);

namespace App\Tests\Contract;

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
use Twig\Node\Expression\Binary\AndBinary;
use Twig\Node\Expression\Binary\EqualBinary;
use Twig\Node\Expression\Binary\NotEqualBinary;
use Twig\Node\Expression\Binary\NotSameAsBinary;
use Twig\Node\Expression\Binary\OrBinary;
use Twig\Node\Expression\Binary\SameAsBinary;
use Twig\Node\Expression\ConditionalExpression;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\Filter\EscapeFilter;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\FunctionExpression;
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
 * @phpstan-type FormTagPart array{kind: 'text', text: string}|array{kind: 'expr', node: Node, versions: VersionMap}
 */
final class TwigAstContractAnalyzer
{
    private int $nextVersion = 0;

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
     * Verify every `<form ... method="post">` in the Twig AST binds `action` to either a literal `path(...)`
     * route or a `|uxor_safe_url('same_origin', null)` expression enclosed in an `IfNode` branch that
     * logically proves the action expression is non-null (distinguishing truthy branches from `else` branches
     * and closed `endif` scopes).
     *
     * @return array{checked: int, problems: list<string>}
     */
    public function auditPostForms(ModuleNode $module, string $templatePath): array
    {
        $this->nextVersion = 0;
        $checked = 0;
        $problems = [];
        /** @var VersionBindings $versionBindings */
        $versionBindings = [];
        $this->walkModule($module, $templatePath, [], $versionBindings, [], [], $checked, $problems);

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
     * @param array<int|string, ModuleNode> $embeddedByIndex
     * @param list<string> $problems
     */
    private function walkModule(
        ModuleNode $module,
        string $templatePath,
        array $versions,
        array &$versionBindings,
        array $assumptions,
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
        $body = $module->getNode('body');
        $this->walkSequence(
            $this->flattenSequence($body),
            $module,
            $templatePath,
            $bodyVersions,
            $versionBindings,
            $assumptions,
            $embeddedByIndex,
            $visitedEmbedded,
            $visitedBlocks,
            $checked,
            $problems,
        );

        // Visit any blocks defined on this module that were not already visited through a BlockReferenceNode
        // (for example `<twig:block name="confirm">` inside an embedded component or blocks in extending templates).
        $blocks = $module->getNode('blocks');
        foreach ($blocks as $blockName => $blockBody) {
            $key = (string) $blockName;
            if (isset($visitedBlocks[$key])) {
                continue;
            }
            $visitedBlocks[$key] = true;
            $blockVersions = $bodyVersions;
            $this->walkSequence(
                $this->flattenSequence($blockBody),
                $module,
                $templatePath,
                $blockVersions,
                $versionBindings,
                $assumptions,
                $embeddedByIndex,
                $visitedEmbedded,
                $visitedBlocks,
                $checked,
                $problems,
            );
        }

        $macros = $module->getNode('macros');
        foreach ($macros as $macro) {
            $macroVersions = [];
            $this->walkSequence(
                $this->flattenSequence($macro),
                $module,
                $templatePath,
                $macroVersions,
                $versionBindings,
                [],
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
                $this->walkModule($embedded, $templatePath, $bodyVersions, $versionBindings, $assumptions, $embeddedByIndex, $checked, $problems);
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
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        /** @var array{line: int, parts: list<FormTagPart>, quote: ?string}|null $openForm */
        $openForm = null;

        foreach ($statements as $stmt) {
            if ($stmt instanceof TextNode) {
                $data = (string) $stmt->getAttribute('data');
                $this->consumeFormText($data, $stmt->getTemplateLine(), $openForm, $templatePath, $versionBindings, $assumptions, $checked, $problems);
                continue;
            }

            if ($stmt instanceof PrintNode) {
                if (null !== $openForm) {
                    $openForm['parts'][] = [
                        'kind' => 'expr',
                        'node' => $this->unwrapAutoEscape($stmt->getNode('expr')),
                        'versions' => $versions,
                    ];
                }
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
                    $values = $stmt->getNode('values');
                    $captureBody = $values instanceof CaptureNode ? $values->getNode('body') : $values;
                    $this->walkSequence(
                        $this->flattenSequence($captureBody),
                        $currentModule,
                        $templatePath,
                        $versions,
                        $versionBindings,
                        $assumptions,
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

            if ($stmt instanceof IfNode) {
                $this->walkIfNode($stmt, $currentModule, $templatePath, $versions, $versionBindings, $assumptions, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                continue;
            }

            if ($stmt instanceof ForNode) {
                $this->walkForNode($stmt, $currentModule, $templatePath, $versions, $versionBindings, $assumptions, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                continue;
            }

            if ($stmt instanceof ComponentNode && $stmt->hasAttribute('embedded_index')) {
                $index = $stmt->getAttribute('embedded_index');
                if ((\is_int($index) || \is_string($index)) && isset($embeddedByIndex[$index])) {
                    $visitedEmbedded[$index] = true;
                    $this->walkModule($embeddedByIndex[$index], $templatePath, $versions, $versionBindings, $assumptions, $embeddedByIndex, $checked, $problems);
                }
                continue;
            }

            if ($stmt instanceof EmbedNode && $stmt->hasAttribute('index')) {
                $index = $stmt->getAttribute('index');
                if ((\is_int($index) || \is_string($index)) && isset($embeddedByIndex[$index])) {
                    $visitedEmbedded[$index] = true;
                    $this->walkModule($embeddedByIndex[$index], $templatePath, $versions, $versionBindings, $assumptions, $embeddedByIndex, $checked, $problems);
                }
                continue;
            }

            if ($stmt instanceof BlockReferenceNode) {
                $blockName = (string) $stmt->getAttribute('name');
                $blocks = $currentModule->getNode('blocks');
                if ($blocks->hasNode($blockName) && !isset($visitedBlocks[$blockName])) {
                    $visitedBlocks[$blockName] = true;
                    $blockVersions = $versions;
                    $this->walkSequence(
                        $this->flattenSequence($blocks->getNode($blockName)),
                        $currentModule,
                        $templatePath,
                        $blockVersions,
                        $versionBindings,
                        $assumptions,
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
                $this->walkWithNode($stmt, $currentModule, $templatePath, $versions, $versionBindings, $assumptions, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                continue;
            }

            if ($stmt instanceof AutoEscapeNode || $stmt instanceof CaptureNode) {
                if ($stmt->hasNode('body')) {
                    $this->walkSequence(
                        $this->flattenSequence($stmt->getNode('body')),
                        $currentModule,
                        $templatePath,
                        $versions,
                        $versionBindings,
                        $assumptions,
                        $embeddedByIndex,
                        $visitedEmbedded,
                        $visitedBlocks,
                        $checked,
                        $problems,
                    );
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
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        $tests = $ifNode->getNode('tests');
        $testCount = \count($tests);
        $entryVersions = $versions;
        $priorFalseAssumptions = $assumptions;
        /** @var list<VersionMap> $exitVersionMaps */
        $exitVersionMaps = [];

        for ($i = 0; $i < $testCount; $i += 2) {
            $condition = $tests->getNode((string) $i);
            $body = $tests->getNode((string) ($i + 1));

            $condVersions = $entryVersions;
            $branchVersions = $entryVersions;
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
                $embeddedByIndex,
                $visitedEmbedded,
                $visitedBlocks,
                $checked,
                $problems,
            );
            $exitVersionMaps[] = $branchVersions;

            $priorFalseAssumptions[] = ['expr' => $condition, 'truthy' => false, 'versions' => $condVersions];
            $this->invalidateInlineAssignments($condition, $entryVersions, $versionBindings);
        }

        if ($ifNode->hasNode('else')) {
            $elseVersions = $entryVersions;
            $this->walkSequence(
                $this->flattenSequence($ifNode->getNode('else')),
                $currentModule,
                $templatePath,
                $elseVersions,
                $versionBindings,
                $priorFalseAssumptions,
                $embeddedByIndex,
                $visitedEmbedded,
                $visitedBlocks,
                $checked,
                $problems,
            );
            $exitVersionMaps[] = $elseVersions;
        } else {
            $exitVersionMaps[] = $entryVersions;
        }

        $versions = $this->mergeBranchVersions($entryVersions, $exitVersionMaps, $versionBindings);
    }

    /**
     * Walk a `ForNode`, shadowing loop targets (`key_target`, `value_target`, `loop`), invalidating
     * loop-carried reassignments inside the body, and merging outer variable mutations on exit.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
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
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        if ($forNode->hasNode('seq')) {
            $this->invalidateInlineAssignments($forNode->getNode('seq'), $versions, $versionBindings);
        }

        $entryVersions = $versions;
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

        if ($forNode->hasNode('else')) {
            $elseVersions = $entryVersions;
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
        } else {
            $exitVersionMaps[] = $entryVersions;
        }

        $versions = $this->mergeBranchVersions($entryVersions, $exitVersionMaps, $versionBindings);
    }

    /**
     * Walk a `WithNode`, binding any statically named variables into an isolated child scope without
     * leaking reassignments back out to the enclosing scope.
     *
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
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
            $embeddedByIndex,
            $visitedEmbedded,
            $visitedBlocks,
            $checked,
            $problems,
        );
    }

    /**
     * Scan a `TextNode`'s HTML content for `<form ...>` opening tags (which may span multiple sibling
     * `TextNode`/`PrintNode` items).
     *
     * @param array{line: int, parts: list<FormTagPart>, quote: ?string}|null $openForm
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     */
    private function consumeFormText(
        string $text,
        int $line,
        ?array &$openForm,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        int &$checked,
        array &$problems,
    ): void {
        $len = \strlen($text);
        $offset = 0;

        while ($offset < $len) {
            if (null === $openForm) {
                if (1 !== preg_match('/<form(?=[\s\/>]|$)/i', $text, $match, \PREG_OFFSET_CAPTURE, $offset)) {
                    return;
                }
                $matchStart = $match[0][1];
                $lineOffset = substr_count(substr($text, 0, $matchStart), "\n");
                $openForm = [
                    'line' => $line + $lineOffset,
                    'parts' => [],
                    'quote' => null,
                ];
                $offset = $matchStart + \strlen($match[0][0]);
                continue;
            }

            $chunkStart = $offset;
            $closed = false;
            while ($offset < $len) {
                $ch = $text[$offset];
                if (null !== $openForm['quote']) {
                    if ($ch === $openForm['quote']) {
                        $openForm['quote'] = null;
                    }
                    ++$offset;
                    continue;
                }
                if ('"' === $ch || "'" === $ch) {
                    $openForm['quote'] = $ch;
                    ++$offset;
                    continue;
                }
                if ('>' === $ch) {
                    if ($offset > $chunkStart) {
                        $openForm['parts'][] = ['kind' => 'text', 'text' => substr($text, $chunkStart, $offset - $chunkStart)];
                    }
                    $this->validateFormTag($openForm['parts'], $openForm['line'], $templatePath, $versionBindings, $assumptions, $checked, $problems);
                    $openForm = null;
                    ++$offset;
                    $closed = true;
                    break;
                }
                ++$offset;
            }

            if (!$closed && $offset > $chunkStart) {
                $openForm['parts'][] = ['kind' => 'text', 'text' => substr($text, $chunkStart, $offset - $chunkStart)];
            }
        }
    }

    /**
     * @param list<FormTagPart> $parts
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     */
    private function validateFormTag(
        array $parts,
        int $line,
        string $templatePath,
        array $versionBindings,
        array $assumptions,
        int &$checked,
        array &$problems,
    ): void {
        $attributes = $this->parseHtmlAttributes($parts);
        $method = $this->staticAttributeValue($attributes['method'] ?? null);
        if (null === $method || 'post' !== strtolower(trim($method))) {
            return;
        }

        ++$checked;

        if (!isset($attributes['action'])) {
            $problems[] = \sprintf('%s:%d: POST <form> is missing an action attribute', $templatePath, $line);

            return;
        }

        $actionTokens = $this->trimStaticWhitespaceTokens($attributes['action']);
        if (1 !== \count($actionTokens) || 'expr' !== $actionTokens[0]['kind']) {
            $problems[] = \sprintf(
                '%s:%d: POST <form> must bind action to a single Twig expression validated with uxor_safe_url(\'same_origin\', null) or a literal path(...) route',
                $templatePath,
                $line,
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
                '%s:%d: POST <form> action must be sanitized with uxor_safe_url(\'same_origin\', null) or be a literal path(...) route',
                $templatePath,
                $line,
            );

            return;
        }

        $varName = $this->variableName($actionExpr);
        if (null !== $varName) {
            $targetCanonicalKey = $this->canonicalVarKey($this->varKey($varName, $actionVersions), $versionBindings);
            if (!$this->isVariableGuarded($targetCanonicalKey, $assumptions, $versionBindings)) {
                $problems[] = \sprintf(
                    '%s:%d: POST <form action="{{ %s }}"> must sit inside an enclosing Twig IfNode branch that proves "%s" is non-null (not unconditional, not in a falsy else branch, and not after endif)',
                    $templatePath,
                    $line,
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
                '%s:%d: POST <form> with an inline uxor_safe_url(\'same_origin\', null) action must sit inside an enclosing Twig IfNode branch proving the sanitized action is non-null',
                $templatePath,
                $line,
            );
        }
    }

    /**
     * Parse HTML attributes from a sequence of text chunks and Twig PrintNode expressions.
     *
     * @param list<FormTagPart> $parts
     * @return array<string, list<FormTagPart>>
     */
    private function parseHtmlAttributes(array $parts): array
    {
        // Flatten into a cursor over atomic items: single characters for text, or whole expr nodes.
        /** @var list<array{kind: 'char', ch: string}|array{kind: 'expr', node: Node, versions: VersionMap}> $stream */
        $stream = [];
        foreach ($parts as $part) {
            if ('expr' === $part['kind']) {
                $stream[] = ['kind' => 'expr', 'node' => $part['node'], 'versions' => $part['versions']];
                continue;
            }
            $len = \strlen($part['text']);
            for ($k = 0; $k < $len; ++$k) {
                $stream[] = ['kind' => 'char', 'ch' => $part['text'][$k]];
            }
        }

        $attributes = [];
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
                ++$i;
                continue;
            }

            // Read attribute name.
            $name = '';
            while ($i < $n && 'char' === $stream[$i]['kind'] && !ctype_space($stream[$i]['ch']) && '=' !== $stream[$i]['ch'] && '/' !== $stream[$i]['ch']) {
                $name .= $stream[$i]['ch'];
                ++$i;
            }
            if ('' === $name) {
                ++$i;
                continue;
            }
            $attrName = strtolower($name);

            while ($i < $n && $isSpace($stream[$i])) {
                ++$i;
            }

            if ($i >= $n || 'char' !== $stream[$i]['kind'] || '=' !== $stream[$i]['ch']) {
                $attributes[$attrName] = [];
                continue;
            }
            ++$i; // consume '='

            while ($i < $n && $isSpace($stream[$i])) {
                ++$i;
            }
            if ($i >= $n) {
                $attributes[$attrName] = [];
                break;
            }

            /** @var list<FormTagPart> $valueParts */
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
                    } else {
                        $textBuf .= $stream[$i]['ch'];
                    }
                    ++$i;
                }
            } else {
                while ($i < $n && !$isSpace($stream[$i])) {
                    if ('expr' === $stream[$i]['kind']) {
                        if ('' !== $textBuf) {
                            $valueParts[] = ['kind' => 'text', 'text' => $textBuf];
                            $textBuf = '';
                        }
                        $valueParts[] = ['kind' => 'expr', 'node' => $stream[$i]['node'], 'versions' => $stream[$i]['versions']];
                    } else {
                        $textBuf .= $stream[$i]['ch'];
                    }
                    ++$i;
                }
            }

            if ('' !== $textBuf) {
                $valueParts[] = ['kind' => 'text', 'text' => $textBuf];
            }
            $attributes[$attrName] = $valueParts;
        }

        return $attributes;
    }

    /**
     * @param list<FormTagPart>|null $parts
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
     * @param list<FormTagPart> $parts
     * @return list<FormTagPart>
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

        if ($expr instanceof ConditionalExpression) {
            $expr2 = $expr->getNode('expr2');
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
}
