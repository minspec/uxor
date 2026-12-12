<?php

declare(strict_types=1);

namespace UXor\Website;

use Symfony\Component\Filesystem\Path;

/**
 * Loads public project boundaries and canonical terms from `config/project/ontology.json` so `recipes.json`
 * stays aligned with `docs/ONTOLOGY.md` and `llms.txt`.
 *
 * @phpstan-type OntologyBoundary array{id: string, title: string, rule: string}
 * @phpstan-type OntologyRelation array{type: string, target: string}
 * @phpstan-type OntologyAntiDefinition array{prior: string, use: string}
 * @phpstan-type OntologyTerm array{
 *     id: string,
 *     term: string,
 *     kind: string,
 *     inKitArchive: bool,
 *     definition: string,
 *     relations: list<OntologyRelation>,
 *     not: list<OntologyAntiDefinition>,
 * }
 * @phpstan-type PublicOntology array{
 *     boundaries: list<OntologyBoundary>,
 *     terms: list<OntologyTerm>,
 * }
 */
final class Ontology
{
    /** @return PublicOntology */
    public static function fromSource(string $sourceRoot): array
    {
        $path = Path::join($sourceRoot, 'config/project/ontology.json');
        if (!is_file($path)) {
            return ['boundaries' => [], 'terms' => []];
        }

        $raw = json_decode((string) file_get_contents($path), true, flags: \JSON_THROW_ON_ERROR);
        if (!\is_array($raw)) {
            throw new \RuntimeException('config/project/ontology.json must contain a JSON object.');
        }

        $boundaries = [];
        if (\is_array($raw['boundaries'] ?? null)) {
            foreach ($raw['boundaries'] as $entry) {
                if (
                    !\is_array($entry)
                    || true !== ($entry['public'] ?? false)
                    || !\is_string($entry['id'] ?? null)
                    || !\is_string($entry['title'] ?? null)
                    || !\is_string($entry['rule'] ?? null)
                ) {
                    continue;
                }
                $boundaries[] = [
                    'id' => $entry['id'],
                    'title' => $entry['title'],
                    'rule' => $entry['rule'],
                ];
            }
        }

        $terms = [];
        if (\is_array($raw['terms'] ?? null)) {
            foreach ($raw['terms'] as $entry) {
                if (
                    !\is_array($entry)
                    || true !== ($entry['public'] ?? false)
                    || !\is_string($entry['id'] ?? null)
                    || !\is_string($entry['term'] ?? null)
                    || !\is_string($entry['kind'] ?? null)
                    || !\is_bool($entry['inKitArchive'] ?? null)
                    || !\is_string($entry['definition'] ?? null)
                ) {
                    continue;
                }

                $relations = [];
                if (\is_array($entry['relations'] ?? null)) {
                    foreach ($entry['relations'] as $rel) {
                        if (\is_array($rel) && \is_string($rel['type'] ?? null) && \is_string($rel['target'] ?? null)) {
                            $relations[] = ['type' => $rel['type'], 'target' => $rel['target']];
                        }
                    }
                }

                $not = [];
                if (\is_array($entry['not'] ?? null)) {
                    foreach ($entry['not'] as $item) {
                        if (\is_array($item) && \is_string($item['prior'] ?? null) && \is_string($item['use'] ?? null)) {
                            $not[] = ['prior' => $item['prior'], 'use' => $item['use']];
                        }
                    }
                }

                $terms[] = [
                    'id' => $entry['id'],
                    'term' => $entry['term'],
                    'kind' => $entry['kind'],
                    'inKitArchive' => $entry['inKitArchive'],
                    'definition' => $entry['definition'],
                    'relations' => $relations,
                    'not' => $not,
                ];
            }
        }

        return ['boundaries' => $boundaries, 'terms' => $terms];
    }
}
