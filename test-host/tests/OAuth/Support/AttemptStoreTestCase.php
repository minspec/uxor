<?php

declare(strict_types=1);

namespace App\Tests\OAuth\Support;

use App\UXor\OAuth\OAuthAttempt;
use App\UXor\OAuth\OAuthAttemptStore;
use App\UXor\OAuth\OAuthChallenge;
use App\UXor\OAuth\OAuthIntent;
use PHPUnit\Framework\TestCase;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\HttpFoundation\Session\Session;
use Symfony\Component\HttpFoundation\Session\Storage\MockArraySessionStorage;
use Symfony\Component\Security\Core\Exception\CustomUserMessageAuthenticationException;

abstract class AttemptStoreTestCase extends TestCase
{
    protected Session $session;
    protected OAuthAttemptStore $attempts;

    protected function setUp(): void
    {
        $this->session = new Session(new MockArraySessionStorage());
        $request = new Request();
        $request->setSession($this->session);
        $requests = new RequestStack();
        $requests->push($request);
        $this->attempts = new OAuthAttemptStore($requests);
    }

    protected function assertRejected(string $state, string $provider): void
    {
        try {
            $this->attempts->consume($state, $provider);
            self::fail('A failed or consumed sign-in attempt must not complete.');
        } catch (CustomUserMessageAuthenticationException $failure) {
            self::assertNotSame('', $failure->getMessageKey());
        }
    }

    protected function expire(OAuthAttempt $attempt): void
    {
        // Model a session saved before expiry without sleeping or exposing a clock in the installed recipe.
        foreach ($this->session->all() as $key => $records) {
            if (!\is_string($key) || !is_array($records) || !isset($records[$attempt->state])) {
                continue;
            }
            $records[$attempt->state] = new OAuthAttempt(
                $attempt->provider,
                new OAuthChallenge($attempt->state, $attempt->verifier, $attempt->nonce),
                new OAuthIntent($attempt->intent, $attempt->target, $attempt->userIdentifier),
                time() - 1,
            );
            $this->session->set($key, $records);
        }
    }
}
