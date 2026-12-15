<?php

namespace App\Tests\OAuth;

use App\Tests\OAuth\Support\AttemptStoreTestCase;
use Symfony\Component\Security\Core\Exception\CustomUserMessageAuthenticationException;

final class AttemptStoreTest extends AttemptStoreTestCase
{
    public function testSeparateTabsAndProvidersKeepTheirOwnReturnPathsAndCredentials(): void
    {
        $first = $this->attempts->begin('github', '/projects/first');
        $second = $this->attempts->begin('google', '/projects/second');
        $third = $this->attempts->begin('github', '/projects/third');

        self::assertCount(3, array_unique([$first->state, $second->state, $third->state]));
        self::assertCount(3, array_unique([$first->verifier, $second->verifier, $third->verifier]));
        self::assertCount(3, array_unique([$first->nonce, $second->nonce, $third->nonce]));
        self::assertSame($second, $this->attempts->consume($second->state, 'google'));
        self::assertSame($first, $this->attempts->consume($first->state, 'github'));
        self::assertSame($third, $this->attempts->consume($third->state, 'github'));
    }

    public function testACompletedAttemptCannotBeUsedAgain(): void
    {
        $attempt = $this->attempts->begin('github', '/projects');
        $this->attempts->consume($attempt->state, 'github');

        $this->expectException(CustomUserMessageAuthenticationException::class);
        $this->attempts->consume($attempt->state, 'github');
    }

    public function testSendingAnAttemptToAnotherProviderConsumesOnlyThatAttempt(): void
    {
        $mismatched = $this->attempts->begin('github', '/projects');
        $otherTab = $this->attempts->begin('google', '/settings');

        $this->assertRejected($mismatched->state, 'google');
        $this->assertRejected($mismatched->state, 'github');
        self::assertSame($otherTab, $this->attempts->consume($otherTab->state, 'google'));
    }

    public function testAnExpiredAttemptCannotCompleteAndDoesNotDisplaceActiveAttempts(): void
    {
        $active = [];
        for ($tab = 0; $tab < 7; ++$tab) {
            $active[] = $this->attempts->begin('github', '/projects/'.$tab);
        }
        $expired = $this->attempts->begin('github', '/expired');
        $this->expire($expired);
        $newest = $this->attempts->begin('google', '/settings');

        $this->assertRejected($expired->state, 'github');
        foreach ($active as $attempt) {
            self::assertSame($attempt, $this->attempts->consume($attempt->state, 'github'));
        }
        self::assertSame($newest, $this->attempts->consume($newest->state, 'google'));
    }

    public function testExpiryIsCheckedAtTheCallbackEvenWithoutANewAttempt(): void
    {
        $attempt = $this->attempts->begin('github', '/projects');
        $this->expire($attempt);

        $this->assertRejected($attempt->state, 'github');
        $this->assertRejected($attempt->state, 'github');
    }

    public function testOnlyTheEightMostRecentAttemptsRemainUsable(): void
    {
        $attempts = [];
        for ($tab = 0; $tab < 9; ++$tab) {
            $attempts[] = $this->attempts->begin('github', '/projects/'.$tab);
        }

        $this->assertRejected($attempts[0]->state, 'github');
        foreach (array_slice($attempts, 1) as $attempt) {
            self::assertSame($attempt, $this->attempts->consume($attempt->state, 'github'));
        }
    }

    public function testALinkAttemptKeepsTheAuthenticatedAccountThatStartedIt(): void
    {
        $attempt = $this->attempts->begin('github', '/settings/accounts', 'link', 'local-user-42');
        $consumed = $this->attempts->consume($attempt->state, 'github');

        self::assertSame('link', $consumed->intent);
        self::assertSame('local-user-42', $consumed->userIdentifier);
        self::assertSame('/settings/accounts', $consumed->target);
    }
}
