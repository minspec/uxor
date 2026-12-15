<?php

namespace App\UXor\OAuth;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/** A provider account, identified independently of its changeable email address. */
#[Exclude]
final class RemoteIdentity
{
    public private(set) ?string $avatarUrl = null;

    public function __construct(
        public readonly string $provider,
        public readonly string $subject,
        public readonly ?string $email,
        public readonly bool $emailVerified,
        public readonly string $displayName,
    ) {
        RemoteIdentityValidator::validateCore($this);
    }

    public function withAvatarUrl(?string $avatarUrl): self
    {
        RemoteIdentityValidator::validateAvatarUrl($avatarUrl);
        $copy = clone $this;
        $copy->avatarUrl = $avatarUrl;

        return $copy;
    }
}
