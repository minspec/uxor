<?php

namespace App\Tests\OAuth;

use App\OAuth\FixtureIdentityStore;
use App\Tests\OAuth\Support\OAuthFlowTestCase;
use App\Tests\Support\FixtureValues;
use App\UXor\OAuth\RemoteIdentity;
use PHPUnit\Framework\Attributes\DataProvider;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\HttpFoundation\Session\Session;
use Symfony\Component\HttpFoundation\Session\Storage\MockArraySessionStorage;
use Symfony\Component\Security\Core\Exception\CustomUserMessageAuthenticationException;

/** Account linking, unlinking, unknown-provider feedback, CSRF enforcement, and session-switch guards. */
final class OAuthAccountLinkingFlowTest extends OAuthFlowTestCase
{
    public function testAUserCanLinkAndUnlinkAProviderAndTheLastSignInHasNoUnlinkForm(): void
    {
        $client = self::createClient();
        $this->signIn($client, 'github');
        self::assertSelectorExists('form[action="/oauth/google/link"] input[name="returnTo"][value="/oauth-fixture/account?section=connections"]');
        $client->submit($client->getCrawler()->filter('form[action="/oauth/google/link"]')->form());
        self::assertResponseRedirects();
        $this->consent($client, $client->followRedirect());
        $client->followRedirect();
        self::assertResponseRedirects('/oauth-fixture/account?section=connections');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
        self::assertSelectorExists('form[action="/oauth/google/unlink"]');
        self::assertSelectorExists('form[action="/oauth/google/unlink"] input[name="returnTo"][value="/oauth-fixture/account?section=connections"]');
        self::assertSelectorExists('form[action="/oauth/github/unlink"]');

        $client->submit($client->getCrawler()->filter('form[action="/oauth/google/unlink"]')->form());
        self::assertResponseRedirects('/oauth-fixture/account?section=connections');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
        self::assertSelectorExists('form[action="/oauth/google/link"]');

        self::assertSelectorNotExists('form[action="/oauth/github/unlink"]');
        self::assertSelectorExists('button[disabled]');
        self::assertSelectorTextContains('body', 'Keep one provider connected so you can sign in again.');
        self::assertSelectorExists('#oauth-identity');
    }

    public function testTheFixtureAccountStoreRejectsRemovingTheLastProvider(): void
    {
        $request = new Request();
        $request->setSession(new Session(new MockArraySessionStorage()));
        $requests = new RequestStack();
        $requests->push($request);
        $store = new FixtureIdentityStore($requests);
        $identity = new RemoteIdentity('github', 'ada-github', 'github@example.test', true, 'Ada Example');
        $user = $store->resolve($identity);

        try {
            $store->unlink($user, 'github', 'ada-github');
            self::fail('Removing the only sign-in must be rejected.');
        } catch (CustomUserMessageAuthenticationException $exception) {
            self::assertSame('Keep at least one connected provider so you can sign in again.', $exception->getMessageKey());
        }
        self::assertCount(1, $store->connected($user));
        self::assertSame($user->getUserIdentifier(), $store->resolve($identity)->getUserIdentifier());
    }

    /** @return iterable<string, array{string, bool, string}> */
    public static function linkFailures(): iterable
    {
        yield 'owned identity' => ['other-account', true, 'This provider account is already connected to another account.'];
        yield 'cancelled linking' => ['standard', false, 'Sign-in was cancelled.'];
    }

    #[DataProvider('linkFailures')]
    public function testFailedLinkingReturnsToTheSameAccountWithoutTransferringAnIdentity(string $scenario, bool $approve, string $message): void
    {
        $client = self::createClient();
        $this->signIn($client, 'github');
        $client->submit($client->getCrawler()->filter('form[action="/oauth/google/link"]')->form());
        $this->consent($client, $client->followRedirect(), $scenario, $approve);
        $client->followRedirect();
        self::assertResponseRedirects('/oauth-fixture/account?section=connections');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('body', $message);
        self::assertSelectorTextContains('#oauth-identity', 'github@example.test');
        self::assertSelectorExists('form[action="/oauth/google/link"]');
    }

    public function testUnknownProvidersReturnUsefulFeedbackOnStartAndLink(): void
    {
        $client = self::createClient();
        $client->request('GET', '/oauth/unknown/start');
        self::assertResponseRedirects('/oauth-fixture/login');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('body', 'This sign-in provider is unavailable. Please choose another.');

        $this->signIn($client, 'github');
        $form = $client->getCrawler()->filter('form[action="/oauth/google/link"]')->form();
        $client->request('POST', '/oauth/unknown/link', $form->getPhpValues());
        self::assertResponseRedirects('/oauth-fixture/account?section=connections');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('body', 'This sign-in provider is unavailable. Please choose another.');
        self::assertSelectorTextContains('#oauth-identity', 'github@example.test');
    }

    /** @return iterable<string, array{string}> */
    public static function accountChanges(): iterable
    {
        yield 'link' => ['link'];
        yield 'unlink' => ['unlink'];
    }

    #[DataProvider('accountChanges')]
    public function testInvalidCsrfRejectsAccountChangesWithoutChangingConnections(string $action): void
    {
        $client = self::createClient();
        $this->signIn($client, 'github');
        $client->submit($client->getCrawler()->filter('form[action="/oauth/google/link"]')->form());
        $this->consent($client, $client->followRedirect());
        $client->followRedirect();
        self::assertResponseRedirects('/oauth-fixture/account?section=connections');
        $client->followRedirect();
        self::assertResponseIsSuccessful();

        $provider = 'link' === $action ? 'facebook' : 'google';
        $client->request('POST', '/oauth/'.$provider.'/'.$action, ['_csrf_token' => FixtureValues::value('invalid'), 'subject' => 'ada-google']);
        self::assertResponseStatusCodeSame(403);

        $client->request('GET', '/oauth-fixture/account');
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('#oauth-identity', 'github@example.test');
        self::assertSelectorExists('form[action="/oauth/facebook/link"]');
        self::assertSelectorExists('form[action="/oauth/google/unlink"] input[name="subject"][value="ada-google"]');
        self::assertSelectorExists('form[action="/oauth/github/unlink"] input[name="subject"][value="ada-github"]');
    }

    public function testAPendingLinkCannotTransferAnIdentityAfterTheSignedInUserChanges(): void
    {
        $client = self::createClient();
        $this->signIn($client, 'github');
        $client->submit($client->getCrawler()->filter('form[action="/oauth/google/link"]')->form());
        self::assertResponseRedirects();
        $pendingAuthorization = $client->getResponse()->headers->get('Location');
        self::assertNotNull($pendingAuthorization);

        // A second provider round trip changes the authenticated account while the first consent remains pending.
        $this->signIn($client, 'github', 'other-account');
        self::assertSelectorTextContains('#oauth-identity', 'existing@example.test');
        $this->consent($client, $client->request('GET', $pendingAuthorization));
        $client->followRedirect();
        self::assertResponseRedirects('/oauth-fixture/login');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('body', 'Sign in to the same account before connecting a provider.');

        $client->request('GET', '/oauth-fixture/account');
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('#oauth-identity', 'existing@example.test');
        self::assertSelectorExists('form[action="/oauth/google/unlink"] input[name="subject"][value="existing-google"]');
        self::assertSelectorNotExists('input[name="subject"][value="ada-google"]');
    }
}
