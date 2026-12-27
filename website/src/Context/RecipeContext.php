<?php

declare(strict_types=1);

namespace UXor\Website\Context;

use PHPStan\PhpDocParser\Ast\PhpDoc\PhpDocTextNode;
use PHPStan\PhpDocParser\Lexer\Lexer;
use PHPStan\PhpDocParser\Parser\ConstExprParser;
use PHPStan\PhpDocParser\Parser\PhpDocParser;
use PHPStan\PhpDocParser\Parser\TokenIterator;
use PHPStan\PhpDocParser\Parser\TypeParser;
use PHPStan\PhpDocParser\ParserConfig;
use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Filesystem\Path;
use Symfony\UX\Toolkit\Component\ComponentDocParser;
use Symfony\UX\Toolkit\Component\PropsDeclarationParser;
use Symfony\UX\Toolkit\Component\StimulusController;
use Symfony\UX\Toolkit\Component\StimulusControllerDocParser;
use Symfony\UX\Toolkit\Dependency\PhpPackageDependency;
use Symfony\UX\Toolkit\Recipe\Recipe;
use Twig\Environment;
use Twig\Loader\ArrayLoader;
use Twig\Source;
use Twig\Token;

/** The files and APIs a recipe supplies directly. No recipe code is loaded or rendered. */
final class RecipeContext
{
    /** @return array<string, mixed> */
    public static function describe(Recipe $recipe): array
    {
        $filesystem = new Filesystem();
        $sources = $hashes = [];
        foreach ($recipe->getFiles() as $file) {
            $path = $recipe->absolutePath.'/'.$file->sourceRelativePathName;
            $resolved = realpath($path);
            if (false === $resolved || Path::canonicalize($resolved) !== Path::canonicalize($path) || !is_file($path)) {
                throw new \RuntimeException('Expected a regular recipe source: '.$path);
            }
            if (isset($sources[$file->destinationRelativePathName])) {
                throw new \RuntimeException('Duplicate recipe destination: '.$file->destinationRelativePathName);
            }
            $bytes = $filesystem->readFile($path);
            $sources[$file->destinationRelativePathName] = $bytes;
            $hashes[$recipe->name.'/'.$file->sourceRelativePathName] = hash('sha256', $bytes);
        }
        ksort($sources, SORT_STRING);
        ksort($hashes, SORT_STRING);

        $capabilities = [];
        foreach ($recipe->manifest->dependencies as $dependency) {
            if (!$dependency instanceof PhpPackageDependency) {
                continue;
            }
            $capability = match ($dependency->name) {
                'symfony/ux-live-component' => 'live',
                'symfony/ux-turbo' => 'turbo',
                'symfony/form' => 'form',
                default => null,
            };
            if (null !== $capability) {
                $capabilities[$capability] = true;
            }
        }

        $controllers = $controllerDocs = $stylesheets = $php = $templates = [];
        $stimulus = new StimulusControllerDocParser();
        foreach ($sources as $path => $bytes) {
            if (str_starts_with($path, 'assets/controllers/') && StimulusController::isFilename($path)) {
                $identifier = StimulusController::identifier($path);
                $controllers[$path] = $identifier;
                $doc = $stimulus->parse($bytes, $identifier);
                if (!$doc->isEmpty()) {
                    $controllerDocs[$identifier] = array_map(static fn (array $items): array => array_map('get_object_vars', $items), get_object_vars($doc));
                }
                $capabilities['interactive'] = true;
            } elseif (str_ends_with($path, '.css')) {
                $stylesheets[] = $path;
                $capabilities['stylesheets'] = true;
            } elseif (str_starts_with($path, 'src/') && str_ends_with($path, '.php')) {
                $php[$path] = $bytes;
                $capabilities['php-classes'] = true;
            } elseif (str_starts_with($path, 'templates/components/') && str_ends_with($path, '.html.twig')) {
                $templates[$path] = $bytes;
            }
        }

        $live = isset($capabilities['live']) ? self::liveComponents($php, $recipe->manifest->name) : [];
        $components = $appTemplates = [];
        $parser = new ComponentDocParser();
        $declarations = new PropsDeclarationParser();
        $twig = new Environment(new ArrayLoader());
        foreach ($templates as $path => $source) {
            $doc = $parser->parse($source);
            $declaration = $declarations->parse($source);
            $blocks = array_map('get_object_vars', $doc->blocks);
            $props = [];
            foreach ($doc->props as $prop) {
                $hasDefault = $declaration?->get($prop->name)?->hasDefault ?? false;
                $entry = ['name' => $prop->name, 'type' => $prop->type, 'description' => $prop->description, 'required' => !$hasDefault];
                if (null !== $prop->default) {
                    $entry['default'] = $prop->default;
                } elseif ($hasDefault) {
                    $entry['default_generated'] = true;
                }
                $props[$prop->name] = $entry;
            }

            // Look for literal markers in Twig's markup and documented options, ignoring ordinary comments.
            $tokens = $twig->tokenize(new Source($source, $path));
            while (!$tokens->isEOF()) {
                $token = $tokens->next();
                $text = $token->test(Token::TEXT_TYPE) ? $token->getValue() : '';
                if (str_contains($text, '<twig:ux:icon')) {
                    $capabilities['icons'] = true;
                }
                if (str_contains($text, 'data-turbo') || str_contains($text, '<turbo-frame') || str_contains($token->getDocumentation() ?? '', 'data-turbo')) {
                    $capabilities['turbo'] = true;
                }
            }

            $name = str_replace('/', ':', substr($path, \strlen('templates/components/'), -\strlen('.html.twig')));
            $api = $live[$path] ?? [];
            if (isset($api['base_class'])) {
                $appTemplates[] = ['template' => $path, 'kind' => 'live-component-base', 'blocks' => $blocks] + $api;
                continue;
            }
            $components[] = [
                'name' => $name,
                'template' => $path,
                'blocks' => $blocks,
                'props' => array_values($props + array_column($api['props'] ?? [], null, 'name')),
            ] + $api;
        }

        $identifiers = array_values($controllers);
        sort($identifiers, SORT_STRING);
        ksort($capabilities, SORT_STRING);
        $interaction = [
            'ships_controller' => [] !== $controllers,
            'controllers' => $identifiers,
            'controller_files' => array_keys($controllers),
            'stylesheets' => $stylesheets,
            'php_classes' => array_keys($php),
            'capabilities' => array_keys($capabilities),
        ];
        if ([] !== $controllerDocs) {
            ksort($controllerDocs, SORT_STRING);
            $interaction['controller_docs'] = $controllerDocs;
        }

        $result = ['files' => array_keys($sources), 'source_files_sha256' => $hashes, 'twig_components' => $components, 'interaction' => $interaction];
        if ([] !== $appTemplates) {
            $result['app_templates'] = $appTemplates;
        }

        return $result;
    }

    /**
     * UXor ships one declaration per PHP file. A concrete Live component names its Twig template.
     * A Live base class leaves registration to the application, using the recipe's named template.
     * Include properties from the class's local traits, independently of file ordering.
     *
     * @param array<string, string> $php
     * @return array<string, array<string, mixed>>
     */
    private static function liveComponents(array $php, string $recipeName): array
    {
        $bindings = $traits = $props = [];
        foreach ($php as $source) {
            $tokens = array_values(array_filter(\PhpToken::tokenize($source, TOKEN_PARSE), static fn (\PhpToken $token): bool => !$token->isIgnorable() || T_DOC_COMMENT === $token->id));
            $namespace = $class = $template = null;
            foreach ($tokens as $i => $token) {
                if (T_NAMESPACE === $token->id) {
                    $namespace = $tokens[$i + 1]->text.'\\';
                } elseif ($token->is([T_CLASS, T_TRAIT]) && T_STRING === $tokens[$i + 1]->id) {
                    $short = $tokens[$i + 1]->text;
                    $class = $namespace.$short;
                    if (null !== $template) {
                        $bindings['templates/'.($template ?: 'components/'.$short.'.html.twig')] = ['php_class' => $class];
                    } elseif (T_ABSTRACT === ($tokens[$i - 1]->id ?? null)) {
                        $bindings['templates/components/'.$recipeName.'.html.twig'] = ['base_class' => $class];
                    }
                } elseif (null !== $class && T_USE === $token->id && T_STRING === $tokens[$i + 1]->id) {
                    $traits[$class][] = $namespace.$tokens[$i + 1]->text;
                } elseif (T_ATTRIBUTE === $token->id) {
                    $attribute = $tokens[$i + 1]->text;
                    if (!\in_array($attribute, ['AsLiveComponent', 'LiveProp'], true)) {
                        continue;
                    }
                    $args = [];
                    for ($j = $i + 2, $depth = 1; $depth; ++$j) {
                        $part = $tokens[$j] ?? throw new \RuntimeException('Incomplete Live attribute.');
                        if ($part->is(['[', T_ATTRIBUTE])) {
                            ++$depth;
                        } elseif (']' === $part->text) {
                            --$depth;
                        } elseif (1 === $depth && ':' === ($tokens[$j + 1]->text ?? null)) {
                            $args[$part->text] = $tokens[$j + 2];
                        }
                    }
                    if ('AsLiveComponent' === $attribute) {
                        if (isset($args['template']) && T_CONSTANT_ENCAPSED_STRING !== $args['template']->id) {
                            throw new \RuntimeException('Expected a literal Live component template.');
                        }
                        $template = trim($args['template']->text ?? '', "'\"");
                    } elseif (null !== $class && T_PUBLIC === $tokens[$j]->id) {
                        $comment = T_DOC_COMMENT === ($tokens[$i - 1]->id ?? null) ? $tokens[$i - 1]->text : null;
                        $props[$class][] = self::liveProp($tokens, $j + 1, $comment, 'true' === ($args['writable']->text ?? null));
                    }
                }
            }
        }

        foreach ($bindings as &$binding) {
            $class = $binding['php_class'] ?? $binding['base_class'];
            $binding['props'] = $props[$class] ?? [];
            foreach ($traits[$class] ?? [] as $trait) {
                array_push($binding['props'], ...($props[$trait] ?? []));
            }
        }

        return $bindings;
    }

    /**
     * @param list<\PhpToken> $tokens
     * @return array<string, mixed>
     */
    private static function liveProp(array $tokens, int $i, ?string $comment, bool $writable): array
    {
        $type = $description = '';
        while (isset($tokens[$i]) && T_VARIABLE !== $tokens[$i]->id) {
            if ($tokens[$i]->is([T_FUNCTION, T_CONST, ';'])) {
                throw new \RuntimeException('Expected a public Live property.');
            }
            $type .= $tokens[$i++]->text;
        }
        if (!isset($tokens[$i + 1])) {
            throw new \RuntimeException('Incomplete Live property.');
        }
        if (str_starts_with($type, '?')) {
            $type = substr($type, 1).'|null';
        }
        if (null !== $comment) {
            $config = new ParserConfig([]);
            $expr = new ConstExprParser($config);
            $parser = new PhpDocParser($config, new TypeParser($config, $expr), $expr);
            $doc = $parser->parse(new TokenIterator((new Lexer($config))->tokenize($comment)));
            $type = (string) ($doc->getVarTagValues()[0]->type ?? $type);
            $text = array_filter($doc->children, static fn ($child): bool => $child instanceof PhpDocTextNode);
            $description = trim(str_replace("\n", ' ', implode(' ', $text)));
        }
        $name = substr($tokens[$i]->text, 1);
        $required = '=' !== $tokens[++$i]->text;
        $prop = ['name' => $name, 'type' => $type, 'description' => $description, 'required' => $required, 'source' => 'php-live-prop'];
        if ($writable) {
            $prop['writable'] = true;
        }
        if (!$required) {
            $default = '';
            while (';' !== ($tokens[++$i]->text ?? null)) {
                $default .= $tokens[$i]->text ?? throw new \RuntimeException('Incomplete default for Live property '.$name);
            }
            $prop['default'] = $default;
        }

        return $prop;
    }
}
