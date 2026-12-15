<?php

namespace App\OAuth;

use App\UXor\OAuth\ProviderInterface;
use App\UXor\OAuth\RemoteIdentity;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\Routing\Generator\UrlGeneratorInterface;
use Symfony\Component\Security\Core\Exception\CustomUserMessageAuthenticationException;

/**
 * The offline provider boundary: the browser sees a local consent page, while exchange reads a one-use grant.
 * There is no HTTP loopback into the test host's single-process PHP server, and the actual authenticator still runs.
 */
final class MockProvider implements ProviderInterface
{
    public function __construct(
        private readonly string $provider,
        private readonly RequestStack $requests,
        private readonly UrlGeneratorInterface $urls,
    ) {
    }

    public function key(): string
    {
        return $this->provider;
    }

    public function authorizationUrl(string $state, string $verifier, string $nonce, string $redirectUri): string
    {
        $session = $this->requests->getSession();
        $ticket = bin2hex(random_bytes(24));
        $authorizations = FixtureGrantStore::authorizations($session);
        $authorizations[$ticket] = [
            'provider' => $this->provider,
            'state' => $state,
            'challenge' => hash('sha256', $verifier),
            'nonce' => $nonce,
            'redirect' => $redirectUri,
            'expires' => time() + 300,
        ];
        $session->set(FixtureGrantStore::AUTHORIZATIONS, $authorizations);

        return $this->urls->generate('app_oauth_fixture_authorize', ['provider' => $this->provider, 'ticket' => $ticket]);
    }

    /** @return array{provider: string, state: string, challenge: string, nonce: string, redirect: string, expires: int} */
    public function authorization(string $ticket): array
    {
        $authorization = FixtureGrantStore::authorizations($this->requests->getSession())[$ticket] ?? null;
        if (null === $authorization || $authorization['provider'] !== $this->provider || $authorization['expires'] < time()) {
            throw new CustomUserMessageAuthenticationException('This fixture sign-in expired. Start again.');
        }

        return $authorization;
    }

    public function finish(string $ticket, bool $approve, string $scenario): string
    {
        $session = $this->requests->getSession();
        $authorization = $this->authorization($ticket);
        $authorizations = FixtureGrantStore::authorizations($session);
        unset($authorizations[$ticket]);
        $session->set(FixtureGrantStore::AUTHORIZATIONS, $authorizations);

        $parameters = ['state' => $authorization['state']];
        if (!$approve) {
            $parameters['error'] = 'access_denied';
        } else {
            $code = bin2hex(random_bytes(24));
            $grants = FixtureGrantStore::grants($session);
            $grants[$code] = $authorization + ['scenario' => $scenario];
            $session->set(FixtureGrantStore::GRANTS, $grants);
            $parameters['code'] = $code;
        }

        return $authorization['redirect'].'?'.http_build_query($parameters, '', '&', \PHP_QUERY_RFC3986);
    }

    public function exchange(string $code, string $verifier, string $nonce, string $redirectUri): RemoteIdentity
    {
        $session = $this->requests->getSession();
        $grants = FixtureGrantStore::grants($session);
        $grant = $grants[$code] ?? null;
        unset($grants[$code]);
        $session->set(FixtureGrantStore::GRANTS, $grants);

        if (
            null === $grant
            || $grant['provider'] !== $this->provider
            || $grant['expires'] < time()
            || !hash_equals($grant['challenge'], hash('sha256', $verifier))
            || !hash_equals($grant['nonce'], $nonce)
            || $grant['redirect'] !== $redirectUri
        ) {
            throw new CustomUserMessageAuthenticationException('The fixture provider rejected this sign-in. Start again.');
        }

        $scenario = $grant['scenario'];
        $subject = match ($scenario) {
            'other-account' => 'existing-'.$this->provider,
            'email-collision' => 'unrelated-'.$this->provider,
            default => 'ada-'.$this->provider,
        };
        $email = match ($scenario) {
            'missing-email' => null,
            'email-collision', 'other-account' => 'existing@example.test',
            default => $this->provider.'@example.test',
        };

        return new RemoteIdentity($this->provider, $subject, $email, null !== $email, 'Ada Example');
    }
}
