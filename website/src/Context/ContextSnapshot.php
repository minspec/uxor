<?php

declare(strict_types=1);

namespace UXor\Website\Context;

use Opis\JsonSchema\Errors\ErrorFormatter;
use Opis\JsonSchema\Validator;
use Symfony\Component\Filesystem\Filesystem;
use UXor\Kit\KitReader;
use UXor\Website\RecipeCategories;

/** Build the data-only snapshot understood by Companion's offline importer. */
final class ContextSnapshot
{
    public static function build(string $root, string $ref, string $commit): string
    {
        $root = realpath($root) ?: throw new \RuntimeException('Missing kit root.');
        $reader = new KitReader($root);
        $recipes = $reader->getRecipes();
        $categories = [];
        foreach (RecipeCategories::fromSource($root, $recipes) as $group) {
            foreach ($group['recipes'] as $recipe) {
                $categories[$recipe->name] = $group['title'];
            }
        }

        $fs = new Filesystem();
        $inputs = [];
        $read = static function (string $path) use ($root, $fs, &$inputs): string {
            $bytes = $fs->readFile($root.'/'.$path);
            $inputs[$path] = hash('sha256', $bytes);

            return $bytes;
        };
        $read('website/resources/recipe-categories.json');
        $kit = json_decode($read('manifest.json'), true, flags: JSON_THROW_ON_ERROR);
        $repository = $kit['homepage'];
        $components = [];
        foreach ($recipes as $name => $recipe) {
            $manifest = json_decode($read($name.'/manifest.json'), true, flags: JSON_THROW_ON_ERROR);
            $api = RecipeContext::describe($recipe);
            $inputs += $api['source_files_sha256'];
            $components[$name] = [
                'summary' => $recipe->getDescription() ?? throw new \RuntimeException('Missing recipe description: '.$name),
                'category' => $categories[$name],
                'type' => $manifest['type'],
                'install_command' => 'php bin/console ux:install '.$name.' --kit='.$repository.':'.$ref,
                'manifest' => $manifest,
                'manifest_sha256' => $inputs[$name.'/manifest.json'],
                'documentation' => $name.'/README.md',
                'source_url' => $repository.'/tree/'.$ref.'/'.$name,
                'examples' => array_map(static fn (array $example): array => [
                    'id' => $example['id'],
                    'language' => $example['language'],
                    'preview' => true === ($example['options']['preview'] ?? null),
                ], $reader->getExamples($recipe)),
                'used_in_blocks' => [],
            ] + $api;
        }
        self::resolveDependencies($components, $kit['dependencies'] ?? []);

        $files = $documents = [];
        foreach ((new ContextDocuments($root, $reader, $ref))->documents($components) as $path => $body) {
            $read($path);
            $files['docs/'.$path] = $body;
            $documents[$path] = [
                'path' => 'docs/'.$path,
                'sha256' => hash('sha256', $body),
                'source_sha256' => $inputs[$path],
                'source_url' => $repository.'/blob/'.$ref.'/'.$path,
            ];
        }

        ksort($inputs, SORT_STRING);
        $digest = hash_init('sha256');
        foreach ($inputs as $path => $hash) {
            hash_update($digest, $hash.'  '.$path."\n");
        }
        $files['index.json'] = self::encode([
            'schema_version' => 3,
            'source' => [
                'repository' => $repository,
                'ref' => $ref,
                'inputs_sha256' => hash_final($digest),
                'manifest_sha256' => $inputs['manifest.json'],
                'license' => $kit['license'],
            ],
            'kit' => $kit,
            'components' => $components,
            'documents' => $documents,
        ], 'kit-context-index-v3');

        $snapshot = self::encode(['format' => 1, 'commit' => $commit, 'files' => $files], 'kit-context-v1');
        if (\strlen($snapshot) > 16 * 1024 * 1024) {
            throw new \RuntimeException('Context exceeds the 16 MiB snapshot import limit.');
        }

        return $snapshot;
    }

    /**
     * @param array<string, array<string, mixed>> $components In recipe name order
     * @param array<string, list<string>> $kit Kit-wide package requirements
     */
    private static function resolveDependencies(array &$components, array $kit): void
    {
        foreach (array_keys($components) as $name) {
            $dependencies = self::dependencies($name, $components, $kit, []);
            $delegates = [];
            foreach ($dependencies['recipes'] as $dependency) {
                if ('block' === $components[$name]['type']) {
                    $components[$dependency]['used_in_blocks'][] = $name;
                }
                if ($components[$dependency]['interaction']['ships_controller']) {
                    $delegates[] = $dependency;
                }
            }
            $interaction = $components[$name]['interaction'];
            $interactive = $interaction['ships_controller'] || [] !== $delegates;
            $capabilities = $interaction['capabilities'];
            if ($interactive) {
                $capabilities[] = 'interactive';
            }
            foreach (['form-theme' => 'form', 'turbo' => 'turbo'] as $recipe => $capability) {
                if ($name === $recipe || \in_array($recipe, $dependencies['recipes'], true)) {
                    $capabilities[] = $capability;
                }
            }
            $components[$name]['interactive'] = $interactive;
            $components[$name]['interaction']['delegated_interactive_recipes'] = $delegates;
            $components[$name]['interaction']['capabilities'] = self::sorted($capabilities);
        }
    }

    /** Resolve each recipe once, including the packages of its transitive dependencies. */
    private static function dependencies(string $name, array &$components, array $kit, array $visiting): array
    {
        if (isset($components[$name]['resolved_dependencies'])) {
            return $components[$name]['resolved_dependencies'];
        }
        if (!isset($components[$name]) || isset($visiting[$name])) {
            throw new \RuntimeException('Unknown or cyclic recipe dependency: '.implode(' -> ', [...array_keys($visiting), $name]));
        }
        $visiting[$name] = true;
        $direct = $components[$name]['manifest']['dependencies'] ?? [];
        $result = [
            'recipes' => $direct['recipe'] ?? [],
            'composer' => [...($kit['composer'] ?? []), ...($direct['composer'] ?? [])],
            'importmap' => [...($kit['importmap'] ?? []), ...($direct['importmap'] ?? [])],
        ];
        foreach ($direct['recipe'] ?? [] as $dependency) {
            foreach (self::dependencies($dependency, $components, $kit, $visiting) as $key => $values) {
                array_push($result[$key], ...$values);
            }
        }

        return $components[$name]['resolved_dependencies'] = array_map(self::sorted(...), $result);
    }

    /** @param list<string> $values */
    private static function sorted(array $values): array
    {
        $values = array_unique($values);
        sort($values, SORT_STRING);

        return $values;
    }

    private static function encode(array $data, string $name): string
    {
        $json = json_encode($data, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR)."\n";
        $schema = (new Filesystem())->readFile(\dirname(__DIR__, 3).'/config/tools/'.$name.'.schema.json');
        $result = (new Validator())->validate(json_decode($json, flags: JSON_THROW_ON_ERROR), json_decode($schema, flags: JSON_THROW_ON_ERROR));
        if (!$result->isValid()) {
            $errors = (new ErrorFormatter())->format($result->error());
            throw new \RuntimeException($name.' validation failed: '.json_encode($errors, JSON_THROW_ON_ERROR));
        }

        return $json;
    }
}
