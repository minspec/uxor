<?php

declare(strict_types=1);

namespace App\UXor\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** Per-attempt cryptographic proof values bound to an OAuth authorization redirect. */
#[Exclude]
final readonly class OAuthChallenge
{
    public function __construct(
        public string $state,
        public string $verifier,
        public string $nonce,
    ) {}
}
