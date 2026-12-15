<?php

declare(strict_types=1);

namespace App\UXor\OAuth;

use Symfony\Bundle\SecurityBundle\Security;
use Symfony\Component\DependencyInjection\Attribute\Exclude;
use Symfony\Component\HttpFoundation\Request;

/** Resolves a safe app-local destination path for OAuth start, link and unlink flows. */
#[Exclude]
final class OAuthTargetResolver
{
    public static function resolve(Request $request, Security $security, string $defaultUrl): string
    {
        $target = $request->query->all()['returnTo'] ?? $request->request->all()['returnTo'] ?? null;
        if (\is_string($target) && OAuthAttemptStore::isSafeTarget($target)) {
            return $target;
        }
        $saved = self::savedTargetPath($request, $security);
        if (null !== $saved) {
            return $saved;
        }

        return $defaultUrl;
    }

    private static function savedTargetPath(Request $request, Security $security): ?string
    {
        $firewall = $security->getFirewallConfig($request)?->getName();
        if (null === $firewall) {
            return null;
        }
        $saved = $request->getSession()->get('_security.'.$firewall.'.target_path');
        if (!\is_string($saved)) {
            return null;
        }
        // Symfony records absolute URLs. Accept only this origin, then store a local path for the callback.
        $origin = $request->getSchemeAndHttpHost();
        if (str_starts_with($saved, $origin.'/')) {
            $saved = substr($saved, \strlen($origin));
        }

        return OAuthAttemptStore::isSafeTarget($saved) ? $saved : null;
    }
}
