<?php

declare(strict_types=1);

namespace UXor\AnalysisEvaluation;

use Composer\Semver\Semver;

function supportsVersion(string $version): bool
{
    return Semver::satisfies($version, '^1.0');
}
