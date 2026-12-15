<?php

declare(strict_types=1);

namespace App\Tests\Contract;

/**
 * One unfinished start tag. A conditional raw expression forks the tag for each
 * branch, keeping accumulated parts and the current quote local to that branch.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 */
final class OpenTag
{
    /** @var list<TagPart> */
    public private(set) array $parts = [];

    /** @var list<list<InlineBranch>> */
    public private(set) array $conditionalGroups = [];

    private ?string $quote = null;

    /** @param 'form'|'button'|'input' $tag */
    public function __construct(
        public readonly string $tag,
        public readonly int $line,
    ) {}

    public function isQuoted(): bool
    {
        return null !== $this->quote;
    }

    /** @param TagPart $part */
    public function appendPart(array $part): void
    {
        $this->parts[] = $part;
    }

    /** @param list<InlineBranch> $branches */
    public function appendConditionalGroup(array $branches): void
    {
        $this->conditionalGroups[] = $branches;
    }

    /** Return the offset after the closing '>', or null if the tag continues in another Twig node. */
    public function consumeText(string $text, int $start): ?int
    {
        $length = \strlen($text);
        for ($offset = $start; $offset < $length; ++$offset) {
            $ch = $text[$offset];
            if (null !== $this->quote) {
                if ($ch === $this->quote) {
                    $this->quote = null;
                }
                continue;
            }
            if ('>' === $ch) {
                break;
            }
            if ('"' === $ch || "'" === $ch) {
                $this->quote = $ch;
            }
        }

        if ($offset > $start) {
            $this->appendPart(['kind' => 'text', 'text' => substr($text, $start, $offset - $start)]);
        }

        return $offset < $length ? $offset + 1 : null;
    }
}
