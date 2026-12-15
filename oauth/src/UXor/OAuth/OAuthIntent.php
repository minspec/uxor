<?php

declare(strict_types=1);

namespace App\UXor\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** User-flow context carried across an OAuth redirect: login or explicit account linking. */
#[Exclude]
final readonly class OAuthIntent
{
    public function __construct(
        public string $intent,
        public string $target,
        public ?string $userIdentifier,
    ) {}
}
