<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Accumulates inline text chunks and quote state inside an HTML start-tag branch sequence.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class InlineTextScanner
{
    public ?string $quote = null;
    public bool $firstTokenChecked = false;
    public bool $startsMidWord = false;

    /** @var list<TagPart> */
    public array $parts = [];

    public function __construct(
        private readonly bool $precedingEndsMidWord,
    ) {}

    public function consumeText(string $data): void
    {
        if (!$this->firstTokenChecked && '' !== $data) {
            $this->firstTokenChecked = true;
            $this->startsMidWord = $this->precedingEndsMidWord && !ctype_space($data[0]);
        }
        $len = \strlen($data);
        for ($i = 0; $i < $len; ++$i) {
            $ch = $data[$i];
            if (null !== $this->quote) {
                if ($ch === $this->quote) {
                    $this->quote = null;
                }
                continue;
            }
            if ('"' === $ch || "'" === $ch) {
                $this->quote = $ch;
            } elseif ('>' === $ch) {
                if ($i > 0) {
                    $this->parts[] = ['kind' => 'text', 'text' => substr($data, 0, $i)];
                }

                return;
            }
        }
        if ($len > 0) {
            $this->parts[] = ['kind' => 'text', 'text' => $data];
        }
    }
}
