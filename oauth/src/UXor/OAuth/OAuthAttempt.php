<?php

namespace App\UXor\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

#[Exclude]
final readonly class OAuthAttempt
{
    public string $state;
    public string $verifier;
    public string $nonce;
    public string $intent;
    public string $target;
    public ?string $userIdentifier;

    public function __construct(
        public string $provider,
        OAuthChallenge $challenge,
        OAuthIntent $context,
        public int $expiresAt,
    ) {
        $this->state = $challenge->state;
        $this->verifier = $challenge->verifier;
        $this->nonce = $challenge->nonce;
        $this->intent = $context->intent;
        $this->target = $context->target;
        $this->userIdentifier = $context->userIdentifier;
    }
}
