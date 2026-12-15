<?php

declare(strict_types=1);

namespace App\Tests\Functional;

use App\EventListener\LabLogoutFlashListener;
use App\Tests\Support\HostServices;
use Symfony\Bundle\FrameworkBundle\Test\WebTestCase;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Session\Session;
use Symfony\Component\HttpFoundation\Session\SessionInterface;
use Symfony\Component\HttpFoundation\Session\Storage\MockArraySessionStorage;
use Symfony\Component\Security\Core\User\UserProviderInterface;
use Symfony\Component\Security\Http\Event\LogoutEvent;

/**
 * Verifies logout flash handling through the real layout firewall and under sessions without flash support.
 */
final class LabLogoutFlashTest extends WebTestCase
{
    use HostServices;

    public function testLogoutShowsTheSignedOutMessageOnceOnTheLoginPage(): void
    {
        $client = static::createClient();
        $provider = static::getContainer()->get('security.user.provider.concrete.users_in_memory');
        self::checkHostService($provider, UserProviderInterface::class);
        $client->loginUser($provider->loadUserByIdentifier('user@example.com'), 'main');

        $crawler = $client->request('GET', '/lab/layouts/app');
        self::assertResponseIsSuccessful();

        $form = $crawler->selectButton('Sign out')->form();
        $client->submit($form);
        self::assertResponseRedirects('http://localhost/lab/layouts/auth/login');

        $client->followRedirect();
        self::assertResponseIsSuccessful();
        self::assertSelectorTextContains('body', 'You are signed out.');

        $client->request('GET', '/lab/layouts/auth/login');
        self::assertResponseIsSuccessful();
        self::assertStringNotContainsString('You are signed out.', (string) $client->getResponse()->getContent());
    }

    public function testLogoutListenerAddsFlashWhenSessionSupportsFlashBags(): void
    {
        $session = new Session(new MockArraySessionStorage());
        $request = new Request();
        $request->setSession($session);

        (new LabLogoutFlashListener())(new LogoutEvent($request, null));

        self::assertSame(['You are signed out.'], $session->getFlashBag()->get('info'));
    }

    public function testLogoutListenerSkipsFlashWhenSessionHasNoFlashBagOrNoSession(): void
    {
        $listener = new LabLogoutFlashListener();

        $listener(new LogoutEvent(new Request(), null));

        $session = $this->createStub(SessionInterface::class);
        $request = new Request();
        $request->setSession($session);
        $listener(new LogoutEvent($request, null));

        self::assertSame($session, $request->getSession());
    }
}
