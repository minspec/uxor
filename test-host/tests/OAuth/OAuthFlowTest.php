<?php

namespace App\Tests\OAuth;

use App\Tests\OAuth\Support\OAuthFlowTestCase;
use PHPUnit\Framework\Attributes\DataProvider;

/** The real installed controller/authenticator/firewall against the fixture provider boundary for sign-in flows. */
final class OAuthFlowTest extends OAuthFlowTestCase
{
    /** @return iterable<string, array{string}> */
    public static function providers(): iterable
    {
        foreach (['github', 'google', 'facebook'] as $provider) {
            yield $provider => [$provider];
        }
    }

    #[DataProvider('providers')]
    public function testAProviderRoundTripCreatesARealSessionForProtectedRequests(string $provider): void
    {
        $client = self::createClient();
        $client->request('GET', '/oauth-fixture/account');
        self::assertResponseRedirects('/oauth-fixture/login');

        $client->request('POST', '/oauth/google/link');
        self::assertResponseRedirects('/oauth-fixture/login');

        $this->signIn($client, $provider);
        self::assertSelectorTextContains('#oauth-identity', $provider.'@example.test');
        $client->request('GET', '/oauth-fixture/private');
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('turbo-frame#oauth-fixture-private', 'The Symfony session grants access');

        $client->request('GET', '/oauth-fixture/account');
        self::assertResponseIsSuccessful();
        $logout = $client->getCrawler()->selectButton('Sign out of provider fixture')->form();
        $client->submit($logout);
        self::assertResponseRedirects('/oauth-fixture/login');
        $client->request('GET', '/oauth-fixture/private');
        self::assertResponseRedirects('/oauth-fixture/login');
    }

    /** @return iterable<string, array{string, bool, string}> */
    public static function failures(): iterable
    {
        yield 'cancelled' => ['standard', false, 'Sign-in was cancelled.'];
        yield 'missing email' => ['missing-email', true, 'This provider did not share an email address.'];
        yield 'email collision' => ['email-collision', true, 'An account already uses this email address.'];
    }

    #[DataProvider('failures')]
    public function testRejectedProviderFlowsExplainTheNextActionWithoutCreatingASession(string $scenario, bool $approve, string $message): void
    {
        $client = self::createClient();
        $this->consent($client, $this->start($client, 'github'), $scenario, $approve);
        self::assertResponseRedirects();
        $client->followRedirect(); // the callback runs the authenticator
        self::assertResponseRedirects('/oauth-fixture/login');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('body', $message);
        $client->request('GET', '/oauth-fixture/account');
        self::assertResponseRedirects('/oauth-fixture/login');
    }

    public function testAnArbitraryCallbackCannotAuthenticate(): void
    {
        $client = self::createClient();
        $client->request('GET', '/oauth/github/check?state=forged&code=forged');
        self::assertResponseRedirects('/oauth-fixture/login');
        $client->request('GET', '/oauth-fixture/account');
        self::assertResponseRedirects('/oauth-fixture/login');
    }

    public function testSignInReturnsToTheExactProtectedPathSavedByTheFirewall(): void
    {
        $client = self::createClient();
        $client->request('GET', '/oauth-fixture/private?view=secure');
        self::assertResponseRedirects('/oauth-fixture/login');
        $client->followRedirect();
        self::assertResponseIsSuccessful();

        $this->consent($client, $this->start($client, 'github'));
        $client->followRedirect();
        self::assertResponseRedirects('/oauth-fixture/private?view=secure');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('turbo-frame#oauth-fixture-private', 'The Symfony session grants access');
    }

    /** @return iterable<string, array{string}> */
    public static function unsafeTargets(): iterable
    {
        yield 'external origin' => ['returnTo=%2F%2Fexample.test%2Faccount'];
        yield 'malformed field' => ['returnTo%5Bpath%5D=%2Foauth-fixture%2Faccount'];
    }

    #[DataProvider('unsafeTargets')]
    public function testAnUnsafeOrMalformedReturnTargetFallsBackToTheAccountPage(string $query): void
    {
        $client = self::createClient();
        $client->request('GET', '/oauth/github/start?'.$query);
        self::assertResponseRedirects();
        $this->consent($client, $client->followRedirect());
        $client->followRedirect();
        self::assertResponseRedirects('/oauth-fixture/account');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
    }
}
