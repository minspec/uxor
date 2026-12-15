<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Node;

/**
 * Atomic token stream cursor over HTML start-tag TagParts (single characters, Twig expressions, or dynamic markers).
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 * @phpstan-type StreamItem array{kind: 'char', ch: string}|array{kind: 'expr', node: Node, versions: VersionMap}|array{kind: 'dynamic'}
 */
final class HtmlTagStream
{
    public int $pos = 0;

    public readonly int $length;

    /** @param list<StreamItem> $items */
    private function __construct(
        private readonly array $items,
    ) {
        $this->length = \count($items);
    }

    /** @param list<TagPart> $parts */
    public static function fromParts(array $parts): self
    {
        /** @var list<StreamItem> $stream */
        $stream = [];
        foreach ($parts as $part) {
            if ('expr' === $part['kind']) {
                $stream[] = ['kind' => 'expr', 'node' => $part['node'], 'versions' => $part['versions']];
            } elseif ('dynamic' === $part['kind']) {
                $stream[] = ['kind' => 'dynamic'];
            } elseif ('' !== $part['text']) {
                foreach (str_split($part['text']) as $ch) {
                    $stream[] = ['kind' => 'char', 'ch' => $ch];
                }
            }
        }

        return new self($stream);
    }

    public function atEnd(): bool
    {
        return $this->pos >= $this->length;
    }

    /** @return StreamItem */
    public function current(): array
    {
        return $this->items[$this->pos];
    }

    public function isCurrentSpace(): bool
    {
        $item = $this->items[$this->pos];

        return 'char' === $item['kind'] && ctype_space($item['ch']);
    }

    public function isCurrentChar(string $ch): bool
    {
        if ($this->atEnd()) {
            return false;
        }
        $item = $this->items[$this->pos];

        return 'char' === $item['kind'] && $ch === $item['ch'];
    }

    public function skipSpaces(): void
    {
        while (!$this->atEnd() && $this->isCurrentSpace()) {
            ++$this->pos;
        }
    }

    public function skipSpacesAndSlashes(): void
    {
        while (!$this->atEnd() && ($this->isCurrentSpace() || $this->isCurrentChar('/'))) {
            ++$this->pos;
        }
    }
}
