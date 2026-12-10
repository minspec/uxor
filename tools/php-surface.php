#!/usr/bin/env php
<?php

declare(strict_types=1);

/*
 * Extracts a deterministic JSON representation of a PHP file's public API surface using PHP's real lexical
 * tokenizer (PhpToken::tokenize with TOKEN_PARSE):
 *
 * - declarations: class, interface, trait, and enum headers (modifiers, name, extends, implements, backing type)
 * - attributes: normalized PHP attributes on declarations, public members, promoted public properties, and public
 *   method parameters (#[AsTwigComponent], #[AsLiveComponent], #[LiveProp], #[LiveAction], #[Route], ...)
 * - publicSignatures: public constants, properties (including promoted public properties and property hook names),
 *   methods (signatures only; method bodies are skipped), enum cases, and top-level functions/constants
 * - twigRegistrations: TwigFilter, TwigFunction, and TwigTest names registered via `new Twig*(...)` or `#[AsTwig*(...)]`
 *
 * Comments, docblocks, string literals, heredocs, private/protected helpers, and method bodies are ignored.
 *
 * Usage:
 *   php tools/php-surface.php path/to/File.php
 *   php tools/php-surface.php < path/to/File.php
 */

$path = $argv[1] ?? '-';
if ('-' === $path) {
    $source = stream_get_contents(STDIN);
    if (false === $source) {
        fwrite(STDERR, "php-surface: failed to read STDIN\n");
        exit(1);
    }
} else {
    if (!is_file($path) || !is_readable($path)) {
        fwrite(STDERR, sprintf("php-surface: cannot read %s\n", $path));
        exit(1);
    }
    $source = file_get_contents($path);
    if (false === $source) {
        fwrite(STDERR, sprintf("php-surface: failed to read %s\n", $path));
        exit(1);
    }
}

try {
    $surface = extractPhpSurface($source);
} catch (\ParseError $e) {
    fwrite(STDERR, sprintf("php-surface: parse error: %s\n", $e->getMessage()));
    exit(1);
}

fwrite(STDOUT, json_encode($surface, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR)."\n");

/**
 * @return array{
 *     declarations: list<string>,
 *     attributes: list<string>,
 *     publicSignatures: list<string>,
 *     twigRegistrations: list<string>
 * }
 */
function extractPhpSurface(string $source): array
{
    $empty = [
        'declarations' => [],
        'attributes' => [],
        'publicSignatures' => [],
        'twigRegistrations' => [],
    ];

    if ('' === trim($source)) {
        return $empty;
    }

    $rawTokens = \PhpToken::tokenize($source, TOKEN_PARSE);
    $tokens = [];
    foreach ($rawTokens as $token) {
        if (
            T_WHITESPACE === $token->id
            || T_COMMENT === $token->id
            || T_DOC_COMMENT === $token->id
            || T_OPEN_TAG === $token->id
            || T_OPEN_TAG_WITH_ECHO === $token->id
            || T_CLOSE_TAG === $token->id
            || T_INLINE_HTML === $token->id
        ) {
            continue;
        }
        $tokens[] = $token;
    }

    if ([] === $tokens) {
        return $empty;
    }

    $declarations = [];
    $attributes = [];
    $publicSignatures = [];
    $twigRegistrations = extractTwigRegistrations($tokens);

    $count = count($tokens);
    $pendingAttrs = [];
    $pendingModifiers = [];

    for ($i = 0; $i < $count; ++$i) {
        $token = $tokens[$i];

        if (T_ATTRIBUTE === $token->id) {
            $parsed = parseAttributeGroup($tokens, $i);
            foreach ($parsed['attributes'] as $attr) {
                $pendingAttrs[] = $attr;
            }
            $i = $parsed['end'];
            continue;
        }

        if (in_array($token->id, [T_FINAL, T_ABSTRACT, T_READONLY], true)) {
            $pendingModifiers[] = $token;
            continue;
        }

        if (
            in_array($token->id, [T_CLASS, T_INTERFACE, T_TRAIT, T_ENUM], true)
            && ($i === 0 || T_DOUBLE_COLON !== $tokens[$i - 1]->id)
            && ($i + 1 < $count && T_STRING === $tokens[$i + 1]->id)
        ) {
            $typeName = $tokens[$i + 1]->text;
            $brace = findTopLevelToken($tokens, $i, $count, ['{']);
            if (null === $brace) {
                break;
            }

            $headerTokens = array_merge($pendingModifiers, array_slice($tokens, $i, $brace - $i));
            $declarations[] = formatTokens($headerTokens);
            recordAttributes($pendingAttrs, $typeName, $attributes);
            $pendingAttrs = [];
            $pendingModifiers = [];

            $bodyEnd = skipBalanced($tokens, $brace, '{', '}');
            parseTypeBody($tokens, $brace + 1, $bodyEnd, $typeName, $attributes, $publicSignatures);
            $i = $bodyEnd;
            continue;
        }

        if (T_NAMESPACE === $token->id) {
            $term = findTopLevelToken($tokens, $i + 1, $count, [';', '{']);
            if (null === $term) {
                break;
            }
            $pendingAttrs = [];
            $pendingModifiers = [];
            $i = $term;
            continue;
        }

        if (T_USE === $token->id) {
            $term = findTopLevelToken($tokens, $i + 1, $count, [';']);
            if (null === $term) {
                break;
            }
            $pendingAttrs = [];
            $pendingModifiers = [];
            $i = $term;
            continue;
        }

        if (T_FUNCTION === $token->id) {
            $nameIdx = $i + 1;
            if ($nameIdx < $count && '&' === $tokens[$nameIdx]->text) {
                ++$nameIdx;
            }
            if ($nameIdx < $count && T_STRING === $tokens[$nameIdx]->id && $nameIdx + 1 < $count && '(' === $tokens[$nameIdx + 1]->text) {
                $fnName = $tokens[$nameIdx]->text;
                $parenOpen = $nameIdx + 1;
                $parenClose = skipBalanced($tokens, $parenOpen, '(', ')');
                $term = findTopLevelToken($tokens, $parenClose + 1, $count, ['{', ';']);
                if (null === $term) {
                    break;
                }

                $paramParts = extractParameters($tokens, $parenOpen + 1, $parenClose);
                foreach ($paramParts['attributes'] as $paramAttr) {
                    recordAttributes([$paramAttr], sprintf('%s(%s)', $fnName, $paramAttr['var']), $attributes);
                }
                recordAttributes($pendingAttrs, $fnName, $attributes);

                $sigTokens = array_merge(
                    array_slice($tokens, $i, $parenOpen - $i + 1),
                    $paramParts['cleanTokens'],
                    array_slice($tokens, $parenClose, $term - $parenClose),
                );
                $publicSignatures[] = formatTokens($sigTokens);

                $pendingAttrs = [];
                $pendingModifiers = [];
                $i = '{' === $tokens[$term]->text ? skipBalanced($tokens, $term, '{', '}') : $term;
                continue;
            }
            // Anonymous closure at top level: skip its body so inner declarations are ignored.
            $term = findTopLevelToken($tokens, $i + 1, $count, ['{', ';']);
            if (null !== $term && '{' === $tokens[$term]->text) {
                $pendingAttrs = [];
                $pendingModifiers = [];
                $i = skipBalanced($tokens, $term, '{', '}');
                continue;
            }
        }

        if (T_CONST === $token->id) {
            $term = findTopLevelToken($tokens, $i + 1, $count, [';']);
            if (null === $term) {
                break;
            }
            $publicSignatures[] = formatTokens(array_slice($tokens, $i, $term - $i));
            $pendingAttrs = [];
            $pendingModifiers = [];
            $i = $term;
            continue;
        }

        if (';' === $token->text || '}' === $token->text) {
            $pendingAttrs = [];
            $pendingModifiers = [];
        }
    }

    return [
        'declarations' => uniqueSorted($declarations),
        'attributes' => uniqueSorted($attributes),
        'publicSignatures' => uniqueSorted($publicSignatures),
        'twigRegistrations' => uniqueSorted($twigRegistrations),
    ];
}

/**
 * @param list<\PhpToken> $tokens
 * @param list<string>    $attributes
 * @param list<string>    $publicSignatures
 */
function parseTypeBody(array $tokens, int $start, int $end, string $typeName, array &$attributes, array &$publicSignatures): void
{
    $modifierIds = [
        T_PUBLIC,
        T_PROTECTED,
        T_PRIVATE,
        T_PUBLIC_SET,
        T_PROTECTED_SET,
        T_PRIVATE_SET,
        T_STATIC,
        T_READONLY,
        T_FINAL,
        T_ABSTRACT,
        T_VAR,
    ];

    $pendingAttrs = [];
    $modifiers = [];

    for ($i = $start; $i < $end; ++$i) {
        $token = $tokens[$i];

        if (T_ATTRIBUTE === $token->id) {
            $parsed = parseAttributeGroup($tokens, $i);
            foreach ($parsed['attributes'] as $attr) {
                $pendingAttrs[] = $attr;
            }
            $i = $parsed['end'];
            continue;
        }

        if (T_USE === $token->id) {
            $term = findTopLevelToken($tokens, $i + 1, $end, [';', '{']);
            if (null === $term) {
                break;
            }
            $i = '{' === $tokens[$term]->text ? skipBalanced($tokens, $term, '{', '}') : $term;
            $pendingAttrs = [];
            $modifiers = [];
            continue;
        }

        if (in_array($token->id, $modifierIds, true)) {
            $modifiers[] = $token;
            continue;
        }

        if (T_CASE === $token->id) {
            $term = findTopLevelToken($tokens, $i + 1, $end, [';']);
            if (null === $term) {
                break;
            }
            $caseName = $i + 1 < $term ? $tokens[$i + 1]->text : '';
            $publicSignatures[] = $typeName.'::'.formatTokens(array_slice($tokens, $i, $term - $i));
            recordAttributes($pendingAttrs, $typeName.'::'.$caseName, $attributes);
            $pendingAttrs = [];
            $modifiers = [];
            $i = $term;
            continue;
        }

        if (T_CONST === $token->id) {
            $term = findTopLevelToken($tokens, $i + 1, $end, [';']);
            if (null === $term) {
                break;
            }
            if (isPublicVisibility($modifiers, true)) {
                $constSlice = array_slice($tokens, $i, $term - $i);
                $constName = extractConstName($constSlice);
                $publicSignatures[] = $typeName.'::'.formatTokens(array_merge($modifiers, $constSlice));
                recordAttributes($pendingAttrs, $typeName.'::'.$constName, $attributes);
            }
            $pendingAttrs = [];
            $modifiers = [];
            $i = $term;
            continue;
        }

        if (T_FUNCTION === $token->id) {
            $nameIdx = $i + 1;
            if ($nameIdx < $end && '&' === $tokens[$nameIdx]->text) {
                ++$nameIdx;
            }
            if ($nameIdx >= $end) {
                break;
            }
            $methodName = $tokens[$nameIdx]->text;
            $parenOpen = findTopLevelToken($tokens, $nameIdx + 1, $end, ['(']);
            if (null === $parenOpen) {
                break;
            }
            $parenClose = skipBalanced($tokens, $parenOpen, '(', ')');
            $term = findTopLevelToken($tokens, $parenClose + 1, $end, ['{', ';']);
            if (null === $term) {
                break;
            }

            $isPublic = isPublicVisibility($modifiers, true);
            $isConstructor = 0 === strcasecmp($methodName, '__construct');
            $paramParts = extractParameters($tokens, $parenOpen + 1, $parenClose);

            if ($isConstructor) {
                foreach ($paramParts['promotedPublic'] as $promoted) {
                    recordAttributes($promoted['attributes'], $typeName.'::'.$promoted['var'], $attributes);
                    if (!$isPublic) {
                        $publicSignatures[] = $typeName.'::'.$promoted['signature'];
                    }
                }
            }

            if ($isPublic) {
                $sigTokens = array_merge(
                    $modifiers,
                    array_slice($tokens, $i, $parenOpen - $i + 1),
                    $paramParts['cleanTokens'],
                    array_slice($tokens, $parenClose, $term - $parenClose),
                );
                $publicSignatures[] = $typeName.'::'.formatTokens($sigTokens);
                recordAttributes($pendingAttrs, $typeName.'::'.$methodName, $attributes);

                $promotedVars = [];
                if ($isConstructor) {
                    foreach ($paramParts['promotedPublic'] as $promoted) {
                        $promotedVars[$promoted['var']] = true;
                    }
                }
                foreach ($paramParts['attributes'] as $paramAttr) {
                    if (!isset($promotedVars[$paramAttr['var']])) {
                        recordAttributes([$paramAttr], sprintf('%s::%s(%s)', $typeName, $methodName, $paramAttr['var']), $attributes);
                    }
                }
            }

            $pendingAttrs = [];
            $modifiers = [];
            $i = '{' === $tokens[$term]->text ? skipBalanced($tokens, $term, '{', '}') : $term;
            continue;
        }

        // Property declaration (visibility/modifier followed by optional type and $variable).
        if ([] !== $modifiers) {
            $term = findTopLevelToken($tokens, $i, $end, [';', '{']);
            if (null === $term) {
                break;
            }
            $propTokens = array_merge($modifiers, array_slice($tokens, $i, $term - $i));
            $propVar = extractFirstVariable($propTokens);
            $hookSummary = '';
            $nextIndex = $term;
            if ('{' === $tokens[$term]->text) {
                $hookEnd = skipBalanced($tokens, $term, '{', '}');
                $hooks = extractPropertyHookNames($tokens, $term + 1, $hookEnd);
                $hookSummary = [] !== $hooks ? ' { '.implode('; ', $hooks).'; }' : ' {}';
                $nextIndex = $hookEnd;
            }

            if (isPublicVisibility($modifiers, false) && '' !== $propVar) {
                $publicSignatures[] = $typeName.'::'.formatTokens($propTokens).$hookSummary;
                recordAttributes($pendingAttrs, $typeName.'::'.$propVar, $attributes);
            }

            $pendingAttrs = [];
            $modifiers = [];
            $i = $nextIndex;
            continue;
        }

        if ('{' === $token->text) {
            $pendingAttrs = [];
            $modifiers = [];
            $i = skipBalanced($tokens, $i, '{', '}');
            continue;
        }

        if (';' === $token->text) {
            $pendingAttrs = [];
            $modifiers = [];
        }
    }
}

/**
 * Extract TwigFilter, TwigFunction, and TwigTest registration names across real PHP tokens:
 * both `new TwigFilter('name', ...)` / `new \Twig\TwigFilter(name: 'name', ...)` and
 * `#[AsTwigFilter('name')]` / `#[AsTwigFunction('name')]` / `#[AsTwigTest('name')]`.
 *
 * @param list<\PhpToken> $tokens
 *
 * @return list<string>
 */
function extractTwigRegistrations(array $tokens): array
{
    $ctorKinds = [
        'twigfilter' => 'TwigFilter',
        'twigfunction' => 'TwigFunction',
        'twigtest' => 'TwigTest',
    ];
    $attrKinds = [
        'astwigfilter' => 'AsTwigFilter',
        'astwigfunction' => 'AsTwigFunction',
        'astwigtest' => 'AsTwigTest',
    ];

    $registrations = [];
    $count = count($tokens);

    for ($i = 0; $i < $count; ++$i) {
        $token = $tokens[$i];

        if (T_NEW === $token->id && $i + 2 < $count && isNameToken($tokens[$i + 1]) && '(' === $tokens[$i + 2]->text) {
            $short = strtolower(shortName($tokens[$i + 1]->text));
            if (isset($ctorKinds[$short])) {
                $parenClose = skipBalanced($tokens, $i + 2, '(', ')');
                $name = extractNameArgument($tokens, $i + 3, $parenClose);
                if (null !== $name) {
                    $registrations[] = $ctorKinds[$short].':'.$name;
                }
            }
            continue;
        }

        if (T_ATTRIBUTE === $token->id) {
            $parsed = parseAttributeGroup($tokens, $i);
            foreach ($parsed['attributes'] as $attr) {
                $short = strtolower($attr['shortName']);
                if (isset($attrKinds[$short]) && null !== $attr['firstStringArg']) {
                    $registrations[] = $attrKinds[$short].':'.$attr['firstStringArg'];
                }
            }
        }
    }

    return $registrations;
}

/**
 * Parse a `#[...]` attribute group into individual normalized attributes.
 *
 * @param list<\PhpToken> $tokens
 *
 * @return array{
 *     attributes: list<array{shortName: string, text: string, firstStringArg: ?string}>,
 *     end: int
 * }
 */
function parseAttributeGroup(array $tokens, int $attrOpen): array
{
    $close = skipBalanced($tokens, $attrOpen, '[', ']');
    $slices = splitTopLevel($tokens, $attrOpen + 1, $close, ',');
    $result = [];

    foreach ($slices as $slice) {
        if ([] === $slice) {
            continue;
        }
        $short = shortName($slice[0]->text);
        $firstStringArg = null;
        if (count($slice) >= 3 && '(' === $slice[1]->text) {
            $innerClose = skipBalanced($slice, 1, '(', ')');
            $firstStringArg = extractNameArgument($slice, 2, $innerClose);
        }
        $result[] = [
            'shortName' => $short,
            'text' => '#['.formatTokens($slice).']',
            'firstStringArg' => $firstStringArg,
        ];
    }

    return ['attributes' => $result, 'end' => $close];
}

/**
 * Parse a parameter list, separating parameter attributes from clean parameter tokens and detecting
 * constructor-promoted public properties.
 *
 * @param list<\PhpToken> $tokens
 *
 * @return array{
 *     cleanTokens: list<\PhpToken>,
 *     attributes: list<array{shortName: string, text: string, var: string}>,
 *     promotedPublic: list<array{var: string, signature: string, attributes: list<array{shortName: string, text: string}>}>
 * }
 */
function extractParameters(array $tokens, int $start, int $end): array
{
    $params = splitTopLevel($tokens, $start, $end, ',');
    $cleanTokens = [];
    $allAttrs = [];
    $promotedPublic = [];

    foreach ($params as $index => $param) {
        if ([] === $param) {
            continue;
        }

        $paramAttrs = [];
        $body = [];
        $pCount = count($param);
        for ($j = 0; $j < $pCount; ++$j) {
            if (T_ATTRIBUTE === $param[$j]->id) {
                $parsed = parseAttributeGroup($param, $j);
                foreach ($parsed['attributes'] as $attr) {
                    $paramAttrs[] = ['shortName' => $attr['shortName'], 'text' => $attr['text']];
                }
                $j = $parsed['end'];
                continue;
            }
            $body[] = $param[$j];
        }

        $varName = extractFirstVariable($body);
        foreach ($paramAttrs as $attr) {
            $allAttrs[] = [
                'shortName' => $attr['shortName'],
                'text' => $attr['text'],
                'var' => $varName,
            ];
        }

        $paramModifiers = [];
        foreach ($body as $tok) {
            if (in_array($tok->id, [T_PUBLIC, T_PROTECTED, T_PRIVATE, T_PUBLIC_SET, T_PROTECTED_SET, T_PRIVATE_SET, T_READONLY], true)) {
                $paramModifiers[] = $tok;
            }
        }
        $hasPublicPromotion = [] !== $paramModifiers && isPublicVisibility($paramModifiers, false);
        if ($hasPublicPromotion && '' !== $varName) {
            $promotedPublic[] = [
                'var' => $varName,
                'signature' => formatTokens($body),
                'attributes' => $paramAttrs,
            ];
        }

        if ($index > 0 && [] !== $cleanTokens) {
            $cleanTokens[] = new \PhpToken(ord(','), ',');
        }
        foreach ($body as $tok) {
            $cleanTokens[] = $tok;
        }
    }

    return [
        'cleanTokens' => $cleanTokens,
        'attributes' => $allAttrs,
        'promotedPublic' => $promotedPublic,
    ];
}

/**
 * Extract hook names (`get`, `set`) from a PHP 8.4 property hook block without including hook bodies.
 *
 * @param list<\PhpToken> $tokens
 *
 * @return list<string>
 */
function extractPropertyHookNames(array $tokens, int $start, int $end): array
{
    $hooks = [];
    for ($i = $start; $i < $end; ++$i) {
        $tok = $tokens[$i];
        if (T_ATTRIBUTE === $tok->id) {
            $i = skipBalanced($tokens, $i, '[', ']');
            continue;
        }
        if (T_STRING === $tok->id && in_array(strtolower($tok->text), ['get', 'set'], true)) {
            $hooks[] = strtolower($tok->text);
            $term = findTopLevelToken($tokens, $i + 1, $end, [';', '{']);
            if (null === $term) {
                break;
            }
            $i = '{' === $tokens[$term]->text ? skipBalanced($tokens, $term, '{', '}') : $term;
            continue;
        }
        if ('{' === $tok->text) {
            $i = skipBalanced($tokens, $i, '{', '}');
        }
    }
    $hooks = array_values(array_unique($hooks));
    sort($hooks, SORT_STRING);

    return $hooks;
}

/**
 * Extract the first positional string argument or a named `name:` string argument from a call argument list.
 *
 * @param list<\PhpToken> $tokens
 */
function extractNameArgument(array $tokens, int $start, int $end): ?string
{
    $args = splitTopLevel($tokens, $start, $end, ',');
    foreach ($args as $idx => $arg) {
        if ([] === $arg) {
            continue;
        }
        if (3 === count($arg) && T_STRING === $arg[0]->id && 'name' === $arg[0]->text && ':' === $arg[1]->text && T_CONSTANT_ENCAPSED_STRING === $arg[2]->id) {
            return unquotePhpString($arg[2]->text);
        }
        if (0 === $idx && 1 === count($arg) && T_CONSTANT_ENCAPSED_STRING === $arg[0]->id) {
            return unquotePhpString($arg[0]->text);
        }
    }

    return null;
}

function unquotePhpString(string $literal): ?string
{
    $len = strlen($literal);
    if ($len < 2) {
        return null;
    }
    $quote = $literal[0];
    $inner = substr($literal, 1, -1);

    if ("'" === $quote) {
        return str_replace(["\\'", '\\\\'], ["'", '\\'], $inner);
    }
    if ('"' === $quote) {
        return stripcslashes($inner);
    }

    return null;
}

/**
 * @param list<\PhpToken> $modifiers
 */
function isPublicVisibility(array $modifiers, bool $defaultPublic): bool
{
    $hasSetVisibility = false;
    foreach ($modifiers as $mod) {
        if (T_PUBLIC === $mod->id || T_VAR === $mod->id) {
            return true;
        }
        if (T_PROTECTED === $mod->id || T_PRIVATE === $mod->id) {
            return false;
        }
        if (in_array($mod->id, [T_PUBLIC_SET, T_PROTECTED_SET, T_PRIVATE_SET], true)) {
            $hasSetVisibility = true;
        }
    }

    return $hasSetVisibility || $defaultPublic;
}

function isTwigRegistrationAttr(string $shortName): bool
{
    return in_array(strtolower($shortName), ['astwigfilter', 'astwigfunction', 'astwigtest'], true);
}

/**
 * @param list<array{shortName: string, text: string}> $attrs
 * @param list<string>                                 $out
 */
function recordAttributes(array $attrs, string $target, array &$out): void
{
    foreach ($attrs as $attr) {
        if (!isTwigRegistrationAttr($attr['shortName'])) {
            $out[] = sprintf('%s @ %s', $attr['text'], $target);
        }
    }
}

function isNameToken(\PhpToken $token): bool
{
    return in_array($token->id, [T_STRING, T_NAME_QUALIFIED, T_NAME_FULLY_QUALIFIED, T_NAME_RELATIVE], true);
}

function shortName(string $name): string
{
    $pos = strrpos($name, '\\');

    return false === $pos ? $name : substr($name, $pos + 1);
}

/**
 * @param list<\PhpToken> $tokens
 */
function extractConstName(array $tokens): string
{
    $last = '';
    foreach ($tokens as $tok) {
        if ('=' === $tok->text) {
            break;
        }
        if (T_STRING === $tok->id) {
            $last = $tok->text;
        }
    }

    return $last;
}

/**
 * @param list<\PhpToken> $tokens
 */
function extractFirstVariable(array $tokens): string
{
    foreach ($tokens as $tok) {
        if ('=' === $tok->text) {
            break;
        }
        if (T_VARIABLE === $tok->id) {
            return $tok->text;
        }
    }

    return '';
}

/**
 * Advance from an opening delimiter (`(`, `[`, `#[`, `{`, `{$`) to its matching closing delimiter.
 *
 * @param list<\PhpToken> $tokens
 */
function skipBalanced(array $tokens, int $openIndex, string $openChar, string $closeChar): int
{
    $count = count($tokens);
    $depth = 0;

    for ($i = $openIndex; $i < $count; ++$i) {
        $tok = $tokens[$i];
        $isOpen = $tok->text === $openChar
            || ('[' === $openChar && T_ATTRIBUTE === $tok->id)
            || ('{' === $openChar && (T_CURLY_OPEN === $tok->id || T_DOLLAR_OPEN_CURLY_BRACES === $tok->id));
        if ($isOpen) {
            ++$depth;
        } elseif ($tok->text === $closeChar) {
            --$depth;
            if (0 === $depth) {
                return $i;
            }
        }
    }

    return $count - 1;
}

function updateDepth(\PhpToken $tok, int &$paren, int &$bracket, int &$brace): void
{
    if ('(' === $tok->text) {
        ++$paren;
    } elseif (')' === $tok->text && $paren > 0) {
        --$paren;
    } elseif ('[' === $tok->text || T_ATTRIBUTE === $tok->id) {
        ++$bracket;
    } elseif (']' === $tok->text && $bracket > 0) {
        --$bracket;
    } elseif ('{' === $tok->text || T_CURLY_OPEN === $tok->id || T_DOLLAR_OPEN_CURLY_BRACES === $tok->id) {
        ++$brace;
    } elseif ('}' === $tok->text && $brace > 0) {
        --$brace;
    }
}

/**
 * Find the first token in `$stopTexts` at nesting depth 0 within `[$start, $end)`.
 *
 * @param list<\PhpToken> $tokens
 * @param list<string>    $stopTexts
 */
function findTopLevelToken(array $tokens, int $start, int $end, array $stopTexts): ?int
{
    $paren = 0;
    $bracket = 0;
    $brace = 0;

    for ($i = $start; $i < $end; ++$i) {
        $tok = $tokens[$i];
        if (0 === $paren && 0 === $bracket && 0 === $brace && in_array($tok->text, $stopTexts, true)) {
            return $i;
        }
        updateDepth($tok, $paren, $bracket, $brace);
    }

    return null;
}

/**
 * Split `[$start, $end)` on `$delimiter` tokens at nesting depth 0.
 *
 * @param list<\PhpToken> $tokens
 *
 * @return list<list<\PhpToken>>
 */
function splitTopLevel(array $tokens, int $start, int $end, string $delimiter): array
{
    $parts = [];
    $current = [];
    $paren = 0;
    $bracket = 0;
    $brace = 0;

    for ($i = $start; $i < $end; ++$i) {
        $tok = $tokens[$i];
        if (0 === $paren && 0 === $bracket && 0 === $brace && $tok->text === $delimiter) {
            $parts[] = $current;
            $current = [];
            continue;
        }
        $current[] = $tok;
        updateDepth($tok, $paren, $bracket, $brace);
    }

    if ([] !== $current) {
        $parts[] = $current;
    }

    return $parts;
}

/**
 * Format a slice of significant PHP tokens canonically (ignoring layout whitespace and trailing commas before `)`/`]`).
 *
 * @param list<\PhpToken> $tokens
 */
function formatTokens(array $tokens): string
{
    // Strip trailing commas directly before `)` or `]` so multiline/single-line formatting normalizes identically.
    $filtered = [];
    $count = count($tokens);
    for ($i = 0; $i < $count; ++$i) {
        if (',' === $tokens[$i]->text && $i + 1 < $count && in_array($tokens[$i + 1]->text, [')', ']'], true)) {
            continue;
        }
        $filtered[] = $tokens[$i];
    }

    $out = '';
    $prev = null;
    foreach ($filtered as $tok) {
        if (null !== $prev && needsSpaceBetween($prev, $tok)) {
            $out .= ' ';
        }
        $out .= $tok->text;
        $prev = $tok;
    }

    return $out;
}

function needsSpaceBetween(\PhpToken $prev, \PhpToken $curr): bool
{
    $p = $prev->text;
    $c = $curr->text;

    // Never add space before closing punctuation, separators, or accessors.
    if (in_array($c, [')', ']', ',', ';', ':', '::', '->', '?->', '|'], true)) {
        return false;
    }
    // Never add space after opening punctuation, unary prefix tokens, or accessors.
    if (in_array($p, ['(', '[', '#[', '::', '->', '?->', '?', '!', '~', '@', '\\', '|', '...'], true)) {
        return false;
    }
    // No space before `(` when invoking a name/method/attribute or grouping after `)`/`]`.
    if ('(' === $c && (isNameToken($prev) || in_array($prev->id, [T_VARIABLE, T_STATIC, T_ARRAY], true) || ')' === $p || ']' === $p)) {
        return false;
    }
    // No space before `[` when indexing a variable/name/expression.
    if ('[' === $c && (isNameToken($prev) || T_VARIABLE === $prev->id || ')' === $p || ']' === $p)) {
        return false;
    }
    // No space around `&` in intersection types (`A&B`) or before `$var` in by-ref params (`string &$x`).
    if ('&' === $p) {
        return false;
    }
    if ('&' === $c && (isNameToken($prev) || ')' === $p)) {
        return false;
    }

    return true;
}

/**
 * @param list<string> $items
 *
 * @return list<string>
 */
function uniqueSorted(array $items): array
{
    $unique = array_values(array_unique($items));
    sort($unique, SORT_STRING);

    return $unique;
}
