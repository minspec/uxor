<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Node;

/**
 * Per-run traversal ledger created fresh for each template audit so separate runs never share stale state.
 *
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 * @phpstan-import-type UnresolvedComponentRef from TwigAstContractAnalyzer
 */
final class AuditRun
{
    public int $nextVersion = 0;

    /** @var VersionBindings */
    public array $versionBindings = [];

    public bool $autoescapeOff = false;

    /** @var array<string, true> */
    public array $activeBlocks = [];

    public int $checked = 0;

    /** @var list<string> */
    public array $problems = [];

    /** @var array<string, true> */
    public array $depComponents = [];

    /** @var array<string, UnresolvedComponentRef> */
    public array $depUnresolvedComponents = [];

    /**
     * @param 'forms'|'icons'|'deps' $mode
     */
    public function __construct(
        public readonly string $mode,
        public readonly string $templatePath,
    ) {}

    public function allocateVersion(): int
    {
        return ++$this->nextVersion;
    }

    public function recordComponent(string $name): void
    {
        $this->depComponents[$name] = true;
    }

    public function recordUnresolvedComponent(int $line, string $reason): void
    {
        $this->depUnresolvedComponents[$line.'|'.$reason] = ['line' => $line, 'reason' => $reason];
    }

    /**
     * @param array<string, int> $rhsVersions
     * @param array<string, int> $versions
     */
    public function assignExpression(string $varName, Node $expr, array $rhsVersions, array &$versions): void
    {
        $version = $this->allocateVersion();
        $versions[$varName] = $version;
        $this->versionBindings[$varName.'#'.$version] = [
            'kind' => 'expr',
            'expr' => $expr,
            'versions' => $rhsVersions,
        ];
    }

    /**
     * @param array<string, int> $versions
     */
    public function assignOpaque(string $varName, array &$versions): void
    {
        $version = $this->allocateVersion();
        $versions[$varName] = $version;
        $this->versionBindings[$varName.'#'.$version] = ['kind' => 'opaque'];
    }
}
