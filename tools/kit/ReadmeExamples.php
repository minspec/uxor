<?php

declare(strict_types=1);

namespace UXor\Kit;

use Symfony\Component\String\Slugger\AsciiSlugger;

/**
 * Extracts fenced JSON-option examples and stable heading-based example IDs from a recipe README.
 */
final class ReadmeExamples
{
    /**
     * @return list<array{id: string, language: string, code: string, options: array<array-key, mixed>}>
     */
    public static function extract(string $recipeName, string $markdown): array
    {
        $doc = str_replace("\r\n", "\n", $markdown);
        $found = preg_match_all('/^```(?<language>\S+)\h+(?<json>\{.*?\})\h*$\R(?<code>.*?)\R```\h*$/ms', $doc, $matches, \PREG_SET_ORDER | \PREG_OFFSET_CAPTURE);
        if (false === $found) {
            throw self::pcreError('find the README examples', $recipeName);
        }
        if (0 === $found) {
            return [];
        }

        $slugger = new AsciiSlugger();
        $usedIds = [];
        $examples = [];
        foreach ($matches as $match) {
            $options = json_decode($match['json'][0], true);
            if (!\is_array($options)) {
                continue;
            }

            $baseId = self::baseId(substr($doc, 0, $match[0][1]), $slugger, $recipeName);
            $id = $baseId;
            for ($i = 2; isset($usedIds[$id]); ++$i) {
                $id = $baseId.'-'.$i;
            }
            $usedIds[$id] = true;

            $examples[] = ['id' => $id, 'language' => $match['language'][0], 'code' => $match['code'][0], 'options' => $options];
        }

        return $examples;
    }

    /**
     * The slug of the last heading above the example; "default" right under the title.
     */
    private static function baseId(string $docBefore, AsciiSlugger $slugger, string $recipe): string
    {
        $prose = preg_replace('/^```.*?^```\h*$/ms', '', $docBefore) ?? throw self::pcreError('name the README example', $recipe);
        $found = preg_match_all('/^(#{1,6})\h+(.+)$/m', $prose, $headings, \PREG_SET_ORDER);
        if (false === $found) {
            throw self::pcreError('name the README example', $recipe);
        }

        $last = end($headings);
        if (false === $last || '#' === $last[1]) {
            return 'default';
        }

        $slug = $slugger->slug($last[2])->lower()->toString();

        return '' === $slug ? 'default' : $slug;
    }

    /**
     * A PCRE error (its backtrack limit on a long README, invalid UTF-8): reading the examples fails naming the step,
     * where the error read as "no examples" or gave the example the id "default".
     */
    private static function pcreError(string $step, string $recipe): \RuntimeException
    {
        return new \RuntimeException(\sprintf('Reading the README examples of %s could not %s: %s.', $recipe, $step, preg_last_error_msg()));
    }
}
