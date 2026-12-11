<?php

declare(strict_types=1);

/**
 * PHP 8.4 token-based security sink scanner for tools/security-policy.mjs.
 *
 * Reads a JSON array of `[{"path": "...", "source": "..."}]` on STDIN and writes a JSON array
 * of `[{"path": "...", "rule": "...", "line": 1, "text": "..."}]` findings to STDOUT.
 *
 * Uses PhpToken::tokenize($source, TOKEN_PARSE) so comments, docblocks, string literals,
 * heredocs/nowdocs, method calls, method declarations, and attribute class names are not
 * misclassified. Detects direct, fully-qualified, relative, and `use`-aliased calls to process
 * execution functions (`exec`, `shell_exec`, `system`, `passthru`, `proc_open`, `popen`,
 * `pcntl_exec`) and `unserialize()`, `eval()`, backtick shell execution, literal string callable
 * indirection (`call_user_func`/`call_user_func_array` with a constant sink name and immediate
 * string callable calls like `'system'($cmd)` or `('system')($cmd)`), `new Process`/`PhpProcess`,
 * and `Process::fromShellCommandline(...)`.
 */

const PROCESS_EXECUTION_FUNCTIONS = [
    'exec' => true,
    'shell_exec' => true,
    'system' => true,
    'passthru' => true,
    'proc_open' => true,
    'popen' => true,
    'pcntl_exec' => true,
];

const CALLABLE_DISPATCH_FUNCTIONS = [
    'call_user_func' => true,
    'call_user_func_array' => true,
];

const NON_GROUPING_PAREN_PREDECESSORS = [
    \T_STRING => true,
    \T_NAME_QUALIFIED => true,
    \T_NAME_FULLY_QUALIFIED => true,
    \T_NAME_RELATIVE => true,
    \T_VARIABLE => true,
    \T_CONSTANT_ENCAPSED_STRING => true,
    \T_ARRAY => true,
    \T_EMPTY => true,
    \T_ISSET => true,
    \T_UNSET => true,
    \T_EVAL => true,
    \T_INCLUDE => true,
    \T_INCLUDE_ONCE => true,
    \T_REQUIRE => true,
    \T_REQUIRE_ONCE => true,
    \T_IF => true,
    \T_ELSEIF => true,
    \T_WHILE => true,
    \T_FOR => true,
    \T_FOREACH => true,
    \T_SWITCH => true,
    \T_MATCH => true,
    \T_CATCH => true,
    \T_DECLARE => true,
    \T_LIST => true,
    \T_FUNCTION => true,
    \T_FN => true,
];

const SYMFONY_PROCESS_CLASSES = [
    'symfony\\component\\process\\process' => true,
    'symfony\\component\\process\\phpprocess' => true,
];

const SHORT_PROCESS_CLASSES = [
    'process' => true,
    'phpprocess' => true,
];

const NAME_TOKENS = [
    \T_STRING => true,
    \T_NAME_QUALIFIED => true,
    \T_NAME_FULLY_QUALIFIED => true,
    \T_NAME_RELATIVE => true,
];

const NON_FUNCTION_CALL_PREDECESSORS = [
    \T_OBJECT_OPERATOR => true,
    \T_NULLSAFE_OBJECT_OPERATOR => true,
    \T_DOUBLE_COLON => true,
    \T_FUNCTION => true,
    \T_NEW => true,
    \T_CONST => true,
    \T_CLASS => true,
    \T_INTERFACE => true,
    \T_TRAIT => true,
    \T_ENUM => true,
    \T_EXTENDS => true,
    \T_IMPLEMENTS => true,
    \T_INSTANCEOF => true,
];

/**
 * @return list<array{path: string, rule: string, line: int, text: string}>
 */
function scanPhpFile(string $path, string $source): array
{
    $rawTokens = \PhpToken::tokenize($source, \TOKEN_PARSE);
    $tokens = [];
    foreach ($rawTokens as $token) {
        if ($token->id === \T_WHITESPACE || $token->id === \T_COMMENT || $token->id === \T_DOC_COMMENT) {
            continue;
        }
        $tokens[] = $token;
    }

    $lines = explode("\n", $source);
    $findings = [];
    $addFinding = static function (string $rule, int $line) use (&$findings, $path, $lines): void {
        $findings[] = [
            'path' => $path,
            'rule' => $rule,
            'line' => $line,
            'text' => trim($lines[$line - 1] ?? ''),
        ];
    };

    $currentNamespace = '';
    $namespaceBodyDepth = 0;
    $inBracketedNamespace = false;
    /** @var array<string, string> $classAliases */
    $classAliases = [];
    /** @var array<string, string> $functionAliases */
    $functionAliases = [];

    $braceDepth = 0;
    /** @var list<int> $backtickBraceDepths */
    $backtickBraceDepths = [];
    // Track PHP 8 #[...] attributes: stack entries are [parenDepth] for each active attribute block.
    $attributeBracketDepth = 0;
    $attributeParenDepth = 0;

    $count = \count($tokens);
    for ($i = 0; $i < $count; ++$i) {
        $token = $tokens[$i];
        $prev = $i > 0 ? $tokens[$i - 1] : null;
        $next = $i + 1 < $count ? $tokens[$i + 1] : null;

        // Track PHP 8 #[...] attribute boundaries so #[System('...')] is not treated as a function call,
        // while `new Process(...)` inside attribute arguments is still scanned.
        if ($token->id === \T_ATTRIBUTE) {
            ++$attributeBracketDepth;
            continue;
        }
        if ($attributeBracketDepth > 0) {
            if ($token->text === '[') {
                ++$attributeBracketDepth;
                continue;
            }
            if ($token->text === ']') {
                --$attributeBracketDepth;
                if ($attributeBracketDepth === 0) {
                    $attributeParenDepth = 0;
                }
                continue;
            }
            if ($token->text === '(') {
                ++$attributeParenDepth;
                continue;
            }
            if ($token->text === ')') {
                $attributeParenDepth = max(0, $attributeParenDepth - 1);
                continue;
            }
        }

        // Track curly brace depth (including string interpolation `{` / `${`).
        if ($token->text === '{' || $token->id === \T_CURLY_OPEN || $token->id === \T_DOLLAR_OPEN_CURLY_BRACES) {
            ++$braceDepth;
            continue;
        }
        if ($token->text === '}') {
            $braceDepth = max(0, $braceDepth - 1);
            if ($inBracketedNamespace && $braceDepth < $namespaceBodyDepth) {
                $currentNamespace = '';
                $namespaceBodyDepth = 0;
                $inBracketedNamespace = false;
                $classAliases = [];
                $functionAliases = [];
            }
            continue;
        }

        // Backtick shell execution operator (`...`).
        if ($token->text === '`') {
            if ($backtickBraceDepths !== [] && $backtickBraceDepths[\count($backtickBraceDepths) - 1] === $braceDepth) {
                array_pop($backtickBraceDepths);
            } else {
                $backtickBraceDepths[] = $braceDepth;
                $addFinding('php-process-execution', $token->line);
            }
            continue;
        }

        // Namespace declaration (`namespace Foo\Bar;` or `namespace Foo\Bar { ... }`).
        if ($token->id === \T_NAMESPACE) {
            $currentNamespace = '';
            $classAliases = [];
            $functionAliases = [];
            $j = $i + 1;
            if ($j < $count && isset(NAME_TOKENS[$tokens[$j]->id])) {
                $currentNamespace = strtolower(ltrim($tokens[$j]->text, '\\'));
                ++$j;
            }
            if ($j < $count && $tokens[$j]->text === '{') {
                ++$braceDepth;
                $inBracketedNamespace = true;
                $namespaceBodyDepth = $braceDepth;
                $i = $j;
            } elseif ($j < $count && $tokens[$j]->text === ';') {
                $inBracketedNamespace = false;
                $namespaceBodyDepth = 0;
                $i = $j;
            }
            continue;
        }

        // Namespace-level `use` import statements (exclude closure `use ($x)` and trait `use` inside classes).
        if ($token->id === \T_USE && $braceDepth === $namespaceBodyDepth && $next !== null && $next->text !== '(') {
            $i = parseUseStatement($tokens, $i, $classAliases, $functionAliases);
            continue;
        }

        // Language construct `eval(...)`.
        if ($token->id === \T_EVAL) {
            $addFinding('php-process-execution', $token->line);
            continue;
        }

        // `new Process(...)` / `new PhpProcess(...)` (FQN, aliased, namespace-aliased, or unaliased short name).
        if ($token->id === \T_NEW && $next !== null && isset(NAME_TOKENS[$next->id])) {
            if (isSymfonyProcessClass($next, $currentNamespace, $classAliases)) {
                $addFinding('php-process-execution', $token->line);
            }
            continue;
        }

        // `Process::fromShellCommandline(...)` (including multi-line, FQN, or aliased Process/PhpProcess).
        if (
            isset(NAME_TOKENS[$token->id])
            && $next !== null
            && $next->id === \T_DOUBLE_COLON
            && $i + 3 < $count
            && $tokens[$i + 2]->id === \T_STRING
            && strtolower($tokens[$i + 2]->text) === 'fromshellcommandline'
            && $tokens[$i + 3]->text === '('
            && isSymfonyProcessClass($token, $currentNamespace, $classAliases)
        ) {
            $addFinding('php-process-execution', $token->line);
            continue;
        }

        // Immediate string callable invocations: `'system'($cmd)` or `('system')($cmd)`.
        if ($token->id === \T_CONSTANT_ENCAPSED_STRING && $attributeBracketDepth === 0) {
            $invokedDirectly = $next !== null && $next->text === '(';
            $invokedParenthesized = false;
            if (!$invokedDirectly && $prev !== null && $prev->text === '(' && $next !== null && $next->text === ')') {
                $left = $i;
                $right = $i;
                while ($left > 0 && $tokens[$left - 1]->text === '(' && $right + 1 < $count && $tokens[$right + 1]->text === ')') {
                    --$left;
                    ++$right;
                }
                if ($right + 1 < $count && $tokens[$right + 1]->text === '(') {
                    $before = $left > 0 ? $tokens[$left - 1] : null;
                    $isCallArgList = $before !== null && (
                        isset(NON_GROUPING_PAREN_PREDECESSORS[$before->id])
                        || $before->text === ')'
                        || $before->text === ']'
                        || $before->text === '}'
                    );
                    if (!$isCallArgList) {
                        $invokedParenthesized = true;
                    }
                }
            }
            if ($invokedDirectly || $invokedParenthesized) {
                $literal = decodeSimpleStringLiteral($token);
                $rule = $literal !== null ? sinkRuleForLiteralCallable($literal) : null;
                if ($rule !== null) {
                    $addFinding($rule, $token->line);
                }
            }
            continue;
        }

        // Direct, FQN, relative, or `use function`-aliased calls to process execution functions,
        // `unserialize()`, or `call_user_func`/`call_user_func_array` with a literal sink name.
        $isByRefDeclaration = $prev !== null && $prev->text === '&' && $i >= 2 && $tokens[$i - 2]->id === \T_FUNCTION;
        if (
            isset(NAME_TOKENS[$token->id])
            && $next !== null
            && $next->text === '('
            && !($attributeBracketDepth === 1 && $attributeParenDepth === 0)
            && !$isByRefDeclaration
            && ($prev === null || !isset(NON_FUNCTION_CALL_PREDECESSORS[$prev->id]))
        ) {
            $resolvedFunction = resolveCalledFunction($token, $currentNamespace, $functionAliases);
            if ($resolvedFunction !== null) {
                if (isset(PROCESS_EXECUTION_FUNCTIONS[$resolvedFunction])) {
                    $addFinding('php-process-execution', $token->line);
                } elseif ($resolvedFunction === 'unserialize') {
                    $addFinding('php-unserialize', $token->line);
                } elseif (isset(CALLABLE_DISPATCH_FUNCTIONS[$resolvedFunction])) {
                    $rule = literalCallableArgSinkRule($tokens, $i + 2);
                    if ($rule !== null) {
                        $addFinding($rule, $token->line);
                    }
                }
            }
        }
    }

    return $findings;
}

/**
 * Parse a namespace-level `use` statement starting at `$start` (`T_USE`) and return the index of `;`.
 *
 * @param list<PhpToken> $tokens
 * @param array<string, string> $classAliases
 * @param array<string, string> $functionAliases
 */
function parseUseStatement(array $tokens, int $start, array &$classAliases, array &$functionAliases): int
{
    $count = \count($tokens);
    $i = $start + 1;
    $kind = 'class';
    if ($i < $count && $tokens[$i]->id === \T_FUNCTION) {
        $kind = 'function';
        ++$i;
    } elseif ($i < $count && $tokens[$i]->id === \T_CONST) {
        $kind = 'const';
        ++$i;
    }

    while ($i < $count && $tokens[$i]->text !== ';') {
        $name = '';
        if (isset(NAME_TOKENS[$tokens[$i]->id])) {
            $name = ltrim($tokens[$i]->text, '\\');
            ++$i;
        } elseif ($tokens[$i]->id === \T_NS_SEPARATOR && $i + 1 < $count && isset(NAME_TOKENS[$tokens[$i + 1]->id])) {
            $name = ltrim($tokens[$i + 1]->text, '\\');
            $i += 2;
        } else {
            ++$i;
            continue;
        }

        // Group use: `use Prefix\{A, B as C, function foo as bar};`
        if ($i + 1 < $count && $tokens[$i]->id === \T_NS_SEPARATOR && $tokens[$i + 1]->text === '{') {
            $prefix = trim($name, '\\');
            $i += 2;
            while ($i < $count && $tokens[$i]->text !== '}') {
                $itemKind = $kind;
                if ($tokens[$i]->id === \T_FUNCTION) {
                    $itemKind = 'function';
                    ++$i;
                } elseif ($tokens[$i]->id === \T_CONST) {
                    $itemKind = 'const';
                    ++$i;
                }

                if ($i >= $count || !isset(NAME_TOKENS[$tokens[$i]->id])) {
                    ++$i;
                    continue;
                }

                $subName = ltrim($tokens[$i]->text, '\\');
                ++$i;
                $alias = null;
                if ($i + 1 < $count && $tokens[$i]->id === \T_AS && $tokens[$i + 1]->id === \T_STRING) {
                    $alias = $tokens[$i + 1]->text;
                    $i += 2;
                }

                $fqn = strtolower($prefix.'\\'.$subName);
                $aliasKey = strtolower($alias ?? lastNameSegment($subName));
                if ($itemKind === 'class') {
                    $classAliases[$aliasKey] = $fqn;
                } elseif ($itemKind === 'function') {
                    $functionAliases[$aliasKey] = $fqn;
                }

                if ($i < $count && $tokens[$i]->text === ',') {
                    ++$i;
                }
            }
            if ($i < $count && $tokens[$i]->text === '}') {
                ++$i;
            }
        } else {
            $alias = null;
            if ($i + 1 < $count && $tokens[$i]->id === \T_AS && $tokens[$i + 1]->id === \T_STRING) {
                $alias = $tokens[$i + 1]->text;
                $i += 2;
            }

            $fqn = strtolower($name);
            $aliasKey = strtolower($alias ?? lastNameSegment($name));
            if ($kind === 'class') {
                $classAliases[$aliasKey] = $fqn;
            } elseif ($kind === 'function') {
                $functionAliases[$aliasKey] = $fqn;
            }
        }

        if ($i < $count && $tokens[$i]->text === ',') {
            ++$i;
        }
    }

    return $i < $count ? $i : $count - 1;
}

function lastNameSegment(string $name): string
{
    $pos = strrpos($name, '\\');

    return $pos === false ? $name : substr($name, $pos + 1);
}

/**
 * @param array<string, string> $classAliases
 */
function isSymfonyProcessClass(\PhpToken $token, string $currentNamespace, array $classAliases): bool
{
    $raw = strtolower($token->text);

    if ($token->id === \T_NAME_FULLY_QUALIFIED) {
        $fqn = ltrim($raw, '\\');

        return isset(SYMFONY_PROCESS_CLASSES[$fqn]) || isset(SHORT_PROCESS_CLASSES[$fqn]);
    }

    if ($token->id === \T_NAME_RELATIVE) {
        $sub = substr($raw, \strlen('namespace\\'));
        $fqn = $currentNamespace !== '' ? $currentNamespace.'\\'.$sub : $sub;

        return isset(SYMFONY_PROCESS_CLASSES[$fqn]) || ($currentNamespace === '' && isset(SHORT_PROCESS_CLASSES[$sub]));
    }

    if ($token->id === \T_NAME_QUALIFIED) {
        $slash = strpos($raw, '\\');
        \assert($slash !== false);
        $head = substr($raw, 0, $slash);
        $tail = substr($raw, $slash + 1);
        if (isset($classAliases[$head])) {
            $fqn = $classAliases[$head].'\\'.$tail;
        } else {
            $fqn = $currentNamespace !== '' ? $currentNamespace.'\\'.$raw : $raw;
        }

        return isset(SYMFONY_PROCESS_CLASSES[$fqn]);
    }

    // Unqualified `T_STRING`.
    if (isset($classAliases[$raw])) {
        return isset(SYMFONY_PROCESS_CLASSES[$classAliases[$raw]]);
    }

    if (isset(SHORT_PROCESS_CLASSES[$raw])) {
        return true;
    }

    if ($currentNamespace !== '') {
        return isset(SYMFONY_PROCESS_CLASSES[$currentNamespace.'\\'.$raw]);
    }

    return false;
}

/**
 * Resolve a called function name to its lowercase global function name if it targets the global
 * namespace (including PHP's unqualified fallback to global functions), or null otherwise.
 *
 * @param array<string, string> $functionAliases
 */
function resolveCalledFunction(\PhpToken $token, string $currentNamespace, array $functionAliases): ?string
{
    $raw = strtolower($token->text);

    if ($token->id === \T_NAME_FULLY_QUALIFIED) {
        $fqn = ltrim($raw, '\\');

        return str_contains($fqn, '\\') ? null : $fqn;
    }

    if ($token->id === \T_NAME_RELATIVE) {
        if ($currentNamespace !== '') {
            return null;
        }
        $sub = substr($raw, \strlen('namespace\\'));

        return str_contains($sub, '\\') ? null : $sub;
    }

    if ($token->id === \T_NAME_QUALIFIED) {
        return null;
    }

    // Unqualified `T_STRING`: check explicit `use function` alias first, then global fallback.
    if (isset($functionAliases[$raw])) {
        $fqn = $functionAliases[$raw];

        return str_contains($fqn, '\\') ? null : $fqn;
    }

    return $raw;
}

/**
 * Inspect the first argument of `call_user_func(...)` / `call_user_func_array(...)` starting at
 * `$argStart` (the token immediately following `(`). Returns the matching sink rule if the first
 * argument is a constant string literal naming a global process-execution or unserialize sink.
 *
 * @param list<PhpToken> $tokens
 */
function literalCallableArgSinkRule(array $tokens, int $argStart): ?string
{
    $count = \count($tokens);
    $idx = $argStart;

    // Support named argument `callback: 'system'`.
    if (
        $idx + 1 < $count
        && $tokens[$idx]->id === \T_STRING
        && strtolower($tokens[$idx]->text) === 'callback'
        && $tokens[$idx + 1]->text === ':'
    ) {
        $idx += 2;
    }

    $openParens = 0;
    while ($idx < $count && $tokens[$idx]->text === '(') {
        ++$openParens;
        ++$idx;
    }

    if ($idx >= $count || $tokens[$idx]->id !== \T_CONSTANT_ENCAPSED_STRING) {
        return null;
    }

    $stringToken = $tokens[$idx];
    $after = $idx + 1;
    while ($openParens > 0) {
        if ($after >= $count || $tokens[$after]->text !== ')') {
            return null;
        }
        --$openParens;
        ++$after;
    }

    if ($after >= $count || ($tokens[$after]->text !== ',' && $tokens[$after]->text !== ')')) {
        return null;
    }

    $literal = decodeSimpleStringLiteral($stringToken);

    return $literal !== null ? sinkRuleForLiteralCallable($literal) : null;
}

/**
 * Decode a constant single- or double-quoted PHP string literal token into its runtime string value.
 */
function decodeSimpleStringLiteral(\PhpToken $token): ?string
{
    if ($token->id !== \T_CONSTANT_ENCAPSED_STRING) {
        return null;
    }

    $text = $token->text;
    if (\strlen($text) < 2) {
        return null;
    }

    $quote = $text[0];
    $body = substr($text, 1, -1);

    if ($quote === "'") {
        return str_replace(['\\\\', "\\'"], ['\\', "'"], $body);
    }

    if ($quote !== '"') {
        return null;
    }

    return preg_replace_callback(
        '/\\\\(?:([\\\\"$nrtvef])|x([0-9a-fA-F]{1,2})|u\{([0-9a-fA-F]+)\}|([0-7]{1,3}))/',
        static function (array $m): string {
            if ($m[1] !== '') {
                return match ($m[1]) {
                    '\\' => '\\',
                    '"' => '"',
                    '$' => '$',
                    'n' => "\n",
                    'r' => "\r",
                    't' => "\t",
                    'v' => "\v",
                    'e' => "\e",
                    'f' => "\f",
                };
            }
            if ($m[2] !== '') {
                return \chr((int) hexdec($m[2]));
            }
            if ($m[3] !== '') {
                $cp = (int) hexdec($m[3]);
                if ($cp <= 0x7F) {
                    return \chr($cp);
                }
                if ($cp <= 0x7FF) {
                    return \chr(0xC0 | ($cp >> 6)).\chr(0x80 | ($cp & 0x3F));
                }
                if ($cp <= 0xFFFF) {
                    return \chr(0xE0 | ($cp >> 12)).\chr(0x80 | (($cp >> 6) & 0x3F)).\chr(0x80 | ($cp & 0x3F));
                }
                if ($cp <= 0x10FFFF) {
                    return \chr(0xF0 | ($cp >> 18)).\chr(0x80 | (($cp >> 12) & 0x3F)).\chr(0x80 | (($cp >> 6) & 0x3F)).\chr(0x80 | ($cp & 0x3F));
                }

                return $m[0];
            }

            return \chr(((int) octdec($m[4])) & 0xFF);
        },
        $body,
    );
}

/**
 * Map a literal callable function name (allowing a leading `\` and arbitrary casing) to its sink rule.
 */
function sinkRuleForLiteralCallable(string $callableName): ?string
{
    $normalized = strtolower(ltrim($callableName, '\\'));
    if ($normalized === '' || str_contains($normalized, '\\')) {
        return null;
    }

    if (isset(PROCESS_EXECUTION_FUNCTIONS[$normalized])) {
        return 'php-process-execution';
    }

    if ($normalized === 'unserialize') {
        return 'php-unserialize';
    }

    return null;
}

$rawInput = stream_get_contents(\STDIN);
if ($rawInput === false) {
    fwrite(\STDERR, "php-sinks: unable to read STDIN\n");
    exit(1);
}

try {
    $payload = json_decode($rawInput, true, 512, \JSON_THROW_ON_ERROR);
} catch (\JsonException $e) {
    fwrite(\STDERR, 'php-sinks: invalid JSON input: '.$e->getMessage()."\n");
    exit(1);
}

if (!\is_array($payload)) {
    fwrite(\STDERR, "php-sinks: expected a JSON array of {path, source} objects\n");
    exit(1);
}

$allFindings = [];
foreach ($payload as $index => $entry) {
    if (!\is_array($entry) || !\is_string($entry['path'] ?? null) || !\is_string($entry['source'] ?? null)) {
        fwrite(\STDERR, \sprintf("php-sinks: invalid file entry at index %d\n", (int) $index));
        exit(1);
    }

    try {
        foreach (scanPhpFile($entry['path'], $entry['source']) as $finding) {
            $allFindings[] = $finding;
        }
    } catch (\ParseError $e) {
        fwrite(\STDERR, \sprintf("php-sinks: parse error in %s:%d: %s\n", $entry['path'], $e->getLine(), $e->getMessage()));
        exit(1);
    }
}

echo json_encode($allFindings, \JSON_THROW_ON_ERROR | \JSON_UNESCAPED_SLASHES);
