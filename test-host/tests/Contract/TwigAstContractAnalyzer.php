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
use Twig\Node\EmbedNode;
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
 * @phpstan-type Assumption array{expr: Node, truthy: bool}
 * @phpstan-type FormTagPart array{kind: 'text', text: string}|array{kind: 'expr', node: Node}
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
        $checked = 0;
        $problems = [];
        $this->walkModule($module, $templatePath, [], [], [], $checked, $problems);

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
     * @param array<string, Node> $bindings
     * @param list<Assumption> $assumptions
     * @param array<int|string, ModuleNode> $embeddedByIndex
     * @param list<string> $problems
     */
    private function walkModule(
        ModuleNode $module,
        string $templatePath,
        array $bindings,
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

        $body = $module->getNode('body');
        $this->walkSequence(
            $this->flattenSequence($body),
            $module,
            $templatePath,
            $bindings,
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
            $this->walkSequence(
                $this->flattenSequence($blockBody),
                $module,
                $templatePath,
                $bindings,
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
            $this->walkSequence(
                $this->flattenSequence($macro),
                $module,
                $templatePath,
                [],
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
                $this->walkModule($embedded, $templatePath, $bindings, $assumptions, $embeddedByIndex, $checked, $problems);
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
     * @param array<string, Node> $bindings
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
        array $bindings,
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
                $this->consumeFormText($data, $stmt->getTemplateLine(), $openForm, $templatePath, $bindings, $assumptions, $checked, $problems);
                continue;
            }

            if ($stmt instanceof PrintNode) {
                if (null !== $openForm) {
                    $openForm['parts'][] = [
                        'kind' => 'expr',
                        'node' => $this->unwrapAutoEscape($stmt->getNode('expr')),
                    ];
                }
                continue;
            }

            if ($stmt instanceof SetNode) {
                if ((bool) $stmt->getAttribute('capture')) {
                    $values = $stmt->getNode('values');
                    $captureBody = $values instanceof CaptureNode ? $values->getNode('body') : $values;
                    $this->walkSequence(
                        $this->flattenSequence($captureBody),
                        $currentModule,
                        $templatePath,
                        $bindings,
                        $assumptions,
                        $embeddedByIndex,
                        $visitedEmbedded,
                        $visitedBlocks,
                        $checked,
                        $problems,
                    );
                } else {
                    $names = [];
                    foreach ($stmt->getNode('names') as $nameNode) {
                        if ($nameNode instanceof AssignContextVariable || $nameNode instanceof NameExpression) {
                            $names[] = (string) $nameNode->getAttribute('name');
                        }
                    }
                    $values = [];
                    foreach ($stmt->getNode('values') as $valueNode) {
                        $values[] = $valueNode;
                    }
                    foreach ($names as $idx => $varName) {
                        if (isset($values[$idx])) {
                            $bindings[$varName] = $values[$idx];
                        }
                    }
                }
                continue;
            }

            if ($stmt instanceof IfNode) {
                $this->walkIfNode($stmt, $currentModule, $templatePath, $bindings, $assumptions, $embeddedByIndex, $visitedEmbedded, $visitedBlocks, $checked, $problems);
                continue;
            }

            if ($stmt instanceof ForNode) {
                $this->walkSequence(
                    $this->flattenSequence($stmt->getNode('body')),
                    $currentModule,
                    $templatePath,
                    $bindings,
                    $assumptions,
                    $embeddedByIndex,
                    $visitedEmbedded,
                    $visitedBlocks,
                    $checked,
                    $problems,
                );
                if ($stmt->hasNode('else')) {
                    $this->walkSequence(
                        $this->flattenSequence($stmt->getNode('else')),
                        $currentModule,
                        $templatePath,
                        $bindings,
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

            if ($stmt instanceof ComponentNode && $stmt->hasAttribute('embedded_index')) {
                $index = $stmt->getAttribute('embedded_index');
                if ((\is_int($index) || \is_string($index)) && isset($embeddedByIndex[$index])) {
                    $visitedEmbedded[$index] = true;
                    $this->walkModule($embeddedByIndex[$index], $templatePath, $bindings, $assumptions, $embeddedByIndex, $checked, $problems);
                }
                continue;
            }

            if ($stmt instanceof EmbedNode && $stmt->hasAttribute('index')) {
                $index = $stmt->getAttribute('index');
                if ((\is_int($index) || \is_string($index)) && isset($embeddedByIndex[$index])) {
                    $visitedEmbedded[$index] = true;
                    $this->walkModule($embeddedByIndex[$index], $templatePath, $bindings, $assumptions, $embeddedByIndex, $checked, $problems);
                }
                continue;
            }

            if ($stmt instanceof BlockReferenceNode) {
                $blockName = (string) $stmt->getAttribute('name');
                $blocks = $currentModule->getNode('blocks');
                if ($blocks->hasNode($blockName) && !isset($visitedBlocks[$blockName])) {
                    $visitedBlocks[$blockName] = true;
                    $this->walkSequence(
                        $this->flattenSequence($blocks->getNode($blockName)),
                        $currentModule,
                        $templatePath,
                        $bindings,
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

            if ($stmt instanceof AutoEscapeNode || $stmt instanceof WithNode || $stmt instanceof CaptureNode) {
                if ($stmt->hasNode('body')) {
                    $this->walkSequence(
                        $this->flattenSequence($stmt->getNode('body')),
                        $currentModule,
                        $templatePath,
                        $bindings,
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
                    $bindings,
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
     * Walk an `IfNode`, propagating exact branch polarity:
     * - `if cond_0`: `cond_0` is true
     * - `elseif cond_k`: `cond_0 .. cond_{k-1}` are false AND `cond_k` is true
     * - `else`: `cond_0 .. cond_{n-1}` are all false
     * - After `endif`: none of the branch assumptions leak into subsequent siblings.
     *
     * @param array<string, Node> $bindings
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
        array $bindings,
        array $assumptions,
        array $embeddedByIndex,
        array &$visitedEmbedded,
        array &$visitedBlocks,
        int &$checked,
        array &$problems,
    ): void {
        $tests = $ifNode->getNode('tests');
        $testCount = \count($tests);
        $priorFalseAssumptions = $assumptions;

        for ($i = 0; $i < $testCount; $i += 2) {
            $condition = $tests->getNode((string) $i);
            $body = $tests->getNode((string) ($i + 1));

            $branchAssumptions = $priorFalseAssumptions;
            $branchAssumptions[] = ['expr' => $condition, 'truthy' => true];

            $this->walkSequence(
                $this->flattenSequence($body),
                $currentModule,
                $templatePath,
                $bindings,
                $branchAssumptions,
                $embeddedByIndex,
                $visitedEmbedded,
                $visitedBlocks,
                $checked,
                $problems,
            );

            $priorFalseAssumptions[] = ['expr' => $condition, 'truthy' => false];
        }

        if ($ifNode->hasNode('else')) {
            $this->walkSequence(
                $this->flattenSequence($ifNode->getNode('else')),
                $currentModule,
                $templatePath,
                $bindings,
                $priorFalseAssumptions,
                $embeddedByIndex,
                $visitedEmbedded,
                $visitedBlocks,
                $checked,
                $problems,
            );
        }
    }

    /**
     * Scan a `TextNode`'s HTML content for `<form ...>` opening tags (which may span multiple sibling
     * `TextNode`/`PrintNode` items).
     *
     * @param array{line: int, parts: list<FormTagPart>, quote: ?string}|null $openForm
     * @param array<string, Node> $bindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     */
    private function consumeFormText(
        string $text,
        int $line,
        ?array &$openForm,
        string $templatePath,
        array $bindings,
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
                    $this->validateFormTag($openForm['parts'], $openForm['line'], $templatePath, $bindings, $assumptions, $checked, $problems);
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
     * @param array<string, Node> $bindings
     * @param list<Assumption> $assumptions
     * @param list<string> $problems
     */
    private function validateFormTag(
        array $parts,
        int $line,
        string $templatePath,
        array $bindings,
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
        if ($this->isLiteralPathCall($actionExpr)) {
            return;
        }

        if (!$this->isSameOriginSanitized($actionExpr, $bindings)) {
            $problems[] = \sprintf(
                '%s:%d: POST <form> action must be sanitized with uxor_safe_url(\'same_origin\', null) or be a literal path(...) route',
                $templatePath,
                $line,
            );

            return;
        }

        $varName = $this->variableName($actionExpr);
        if (null !== $varName) {
            if (!$this->isVariableGuarded($varName, $assumptions, $bindings)) {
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
        if (!$this->isExpressionGuarded($actionExpr, $assumptions, $bindings)) {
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
        /** @var list<array{kind: 'char', ch: string}|array{kind: 'expr', node: Node}> $stream */
        $stream = [];
        foreach ($parts as $part) {
            if ('expr' === $part['kind']) {
                $stream[] = ['kind' => 'expr', 'node' => $part['node']];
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
                        $valueParts[] = ['kind' => 'expr', 'node' => $stream[$i]['node']];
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
                        $valueParts[] = ['kind' => 'expr', 'node' => $stream[$i]['node']];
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
     * @param array<string, Node> $bindings
     * @param array<string, true> $visitedVars
     */
    private function isSameOriginSanitized(Node $expr, array $bindings, array $visitedVars = []): bool
    {
        $expr = $this->unwrapAutoEscape($expr);

        if ($expr instanceof FilterExpression && 'uxor_safe_url' === $this->filterName($expr)) {
            return $this->hasSameOriginNullArguments($expr->getNode('arguments'));
        }

        if ($expr instanceof ConditionalTernary) {
            $left = $expr->getNode('left');
            $right = $expr->getNode('right');
            $leftSafe = $this->isSameOriginSanitized($left, $bindings, $visitedVars);
            $rightSafe = $this->isSameOriginSanitized($right, $bindings, $visitedVars);
            $leftNull = $this->isNullConstant($left);
            $rightNull = $this->isNullConstant($right);

            return ($leftSafe || $rightSafe) && ($leftSafe || $leftNull) && ($rightSafe || $rightNull);
        }

        if ($expr instanceof ConditionalExpression) {
            $expr2 = $expr->getNode('expr2');
            $expr3 = $expr->getNode('expr3');
            $leftSafe = $this->isSameOriginSanitized($expr2, $bindings, $visitedVars);
            $rightSafe = $this->isSameOriginSanitized($expr3, $bindings, $visitedVars);
            $leftNull = $this->isNullConstant($expr2);
            $rightNull = $this->isNullConstant($expr3);

            return ($leftSafe || $rightSafe) && ($leftSafe || $leftNull) && ($rightSafe || $rightNull);
        }

        $varName = $this->variableName($expr);
        if (null !== $varName && isset($bindings[$varName]) && !isset($visitedVars[$varName])) {
            $visitedVars[$varName] = true;

            return $this->isSameOriginSanitized($bindings[$varName], $bindings, $visitedVars);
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
     * @param array<string, Node> $bindings
     */
    private function isVariableGuarded(string $varName, array $assumptions, array $bindings): bool
    {
        foreach ($assumptions as $assumption) {
            if ($this->provesVariableNonNull($assumption['expr'], $assumption['truthy'], $varName, $bindings)) {
                return true;
            }
        }

        return false;
    }

    /**
     * Sound propositional proof over Twig AST boolean/test expressions: returns true only when
     * `($expr === $assumedTruthy)` logically implies `$varName` is non-null (and non-empty).
     *
     * @param array<string, Node> $bindings
     * @param array<string, true> $visitedVars
     */
    private function provesVariableNonNull(Node $expr, bool $assumedTruthy, string $varName, array $bindings, array $visitedVars = []): bool
    {
        $expr = $this->unwrapAutoEscape($expr);
        if ($expr instanceof TrueTest) {
            return $this->provesVariableNonNull($expr->getNode('node'), $assumedTruthy, $varName, $bindings, $visitedVars);
        }

        if ($expr instanceof AndBinary) {
            $left = $expr->getNode('left');
            $right = $expr->getNode('right');

            return $assumedTruthy
                ? ($this->provesVariableNonNull($left, true, $varName, $bindings, $visitedVars)
                    || $this->provesVariableNonNull($right, true, $varName, $bindings, $visitedVars))
                : ($this->provesVariableNonNull($left, false, $varName, $bindings, $visitedVars)
                    && $this->provesVariableNonNull($right, false, $varName, $bindings, $visitedVars));
        }

        if ($expr instanceof OrBinary) {
            $left = $expr->getNode('left');
            $right = $expr->getNode('right');

            return $assumedTruthy
                ? ($this->provesVariableNonNull($left, true, $varName, $bindings, $visitedVars)
                    && $this->provesVariableNonNull($right, true, $varName, $bindings, $visitedVars))
                : ($this->provesVariableNonNull($left, false, $varName, $bindings, $visitedVars)
                    || $this->provesVariableNonNull($right, false, $varName, $bindings, $visitedVars));
        }

        if ($expr instanceof NotUnary) {
            return $this->provesVariableNonNull($expr->getNode('node'), !$assumedTruthy, $varName, $bindings, $visitedVars);
        }

        if ($expr instanceof NullTest) {
            // `var is null` being false proves `var` is non-null.
            return !$assumedTruthy && $this->variableName($expr->getNode('node')) === $varName;
        }

        if ($expr instanceof SameasTest) {
            if ($assumedTruthy || $this->variableName($expr->getNode('node')) !== $varName) {
                return false;
            }
            foreach ($expr->getNode('arguments') as $arg) {
                return $this->isNullOrEmptyConstant($arg);
            }

            return false;
        }

        if ($expr instanceof TestExpression && 'empty' === (string) $expr->getAttribute('name')) {
            // `var is empty` being false proves `var` is non-empty and non-null.
            return !$assumedTruthy && $this->variableName($expr->getNode('node')) === $varName;
        }

        if ($expr instanceof NotEqualBinary || $expr instanceof NotSameAsBinary) {
            if (!$assumedTruthy) {
                return false;
            }

            return $this->comparesVarAgainstNullOrEmpty($expr->getNode('left'), $expr->getNode('right'), $varName);
        }

        if ($expr instanceof EqualBinary || $expr instanceof SameAsBinary) {
            if ($assumedTruthy) {
                return false;
            }

            return $this->comparesVarAgainstNullOrEmpty($expr->getNode('left'), $expr->getNode('right'), $varName);
        }

        $name = $this->variableName($expr);
        if (null !== $name) {
            if ($name === $varName) {
                return $assumedTruthy;
            }

            if (isset($bindings[$name]) && !isset($visitedVars[$name])) {
                $visitedVars[$name] = true;

                return $this->provesVariableNonNull($bindings[$name], $assumedTruthy, $varName, $bindings, $visitedVars);
            }
        }

        return false;
    }

    /**
     * @param list<Assumption> $assumptions
     * @param array<string, Node> $bindings
     */
    private function isExpressionGuarded(Node $targetExpr, array $assumptions, array $bindings): bool
    {
        $targetKey = $this->expressionSignature($targetExpr);
        foreach ($assumptions as $assumption) {
            if ($this->provesExpressionNonNull($assumption['expr'], $assumption['truthy'], $targetKey, $bindings)) {
                return true;
            }
        }

        return false;
    }

    /**
     * @param array<string, Node> $bindings
     * @param array<string, true> $visitedVars
     */
    private function provesExpressionNonNull(Node $expr, bool $assumedTruthy, string $targetSignature, array $bindings, array $visitedVars = []): bool
    {
        $expr = $this->unwrapAutoEscape($expr);
        if ($expr instanceof TrueTest) {
            return $this->provesExpressionNonNull($expr->getNode('node'), $assumedTruthy, $targetSignature, $bindings, $visitedVars);
        }

        if ($expr instanceof AndBinary) {
            $left = $expr->getNode('left');
            $right = $expr->getNode('right');

            return $assumedTruthy
                ? ($this->provesExpressionNonNull($left, true, $targetSignature, $bindings, $visitedVars)
                    || $this->provesExpressionNonNull($right, true, $targetSignature, $bindings, $visitedVars))
                : ($this->provesExpressionNonNull($left, false, $targetSignature, $bindings, $visitedVars)
                    && $this->provesExpressionNonNull($right, false, $targetSignature, $bindings, $visitedVars));
        }

        if ($expr instanceof OrBinary) {
            $left = $expr->getNode('left');
            $right = $expr->getNode('right');

            return $assumedTruthy
                ? ($this->provesExpressionNonNull($left, true, $targetSignature, $bindings, $visitedVars)
                    && $this->provesExpressionNonNull($right, true, $targetSignature, $bindings, $visitedVars))
                : ($this->provesExpressionNonNull($left, false, $targetSignature, $bindings, $visitedVars)
                    || $this->provesExpressionNonNull($right, false, $targetSignature, $bindings, $visitedVars));
        }

        if ($expr instanceof NotUnary) {
            return $this->provesExpressionNonNull($expr->getNode('node'), !$assumedTruthy, $targetSignature, $bindings, $visitedVars);
        }

        if ($expr instanceof NullTest) {
            return !$assumedTruthy && $this->expressionSignature($expr->getNode('node')) === $targetSignature;
        }

        if ($expr instanceof TestExpression && 'empty' === (string) $expr->getAttribute('name')) {
            return !$assumedTruthy && $this->expressionSignature($expr->getNode('node')) === $targetSignature;
        }

        if ($this->expressionSignature($expr) === $targetSignature) {
            return $assumedTruthy;
        }

        $name = $this->variableName($expr);
        if (null !== $name && isset($bindings[$name]) && !isset($visitedVars[$name])) {
            $visitedVars[$name] = true;

            return $this->provesExpressionNonNull($bindings[$name], $assumedTruthy, $targetSignature, $bindings, $visitedVars);
        }

        return false;
    }

    private function expressionSignature(Node $node): string
    {
        $node = $this->unwrapAutoEscape($node);
        while ($node instanceof TrueTest) {
            $node = $this->unwrapAutoEscape($node->getNode('node'));
        }
        $parts = [$node::class];
        foreach (['name', 'value'] as $attr) {
            if ($node->hasAttribute($attr)) {
                $parts[] = $attr.'='.json_encode($node->getAttribute($attr));
            }
        }
        foreach ($node as $key => $child) {
            $parts[] = $key.':'.$this->expressionSignature($child);
        }

        return implode('|', $parts);
    }

    private function comparesVarAgainstNullOrEmpty(Node $left, Node $right, string $varName): bool
    {
        return ($this->variableName($left) === $varName && $this->isNullOrEmptyConstant($right))
            || ($this->variableName($right) === $varName && $this->isNullOrEmptyConstant($left));
    }

    private function isNullConstant(Node $node): bool
    {
        return $node instanceof ConstantExpression && null === $node->getAttribute('value');
    }

    private function isNullOrEmptyConstant(Node $node): bool
    {
        if (!$node instanceof ConstantExpression) {
            return false;
        }
        $value = $node->getAttribute('value');

        return null === $value || '' === $value || false === $value;
    }
}
