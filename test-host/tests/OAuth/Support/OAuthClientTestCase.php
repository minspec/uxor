<?php

declare(strict_types=1);

namespace App\Tests\OAuth\Support;

use App\UXor\OAuth\OAuthAttemptStore;
use App\UXor\OAuth\OAuthClient;
use App\UXor\OAuth\ProviderInterface;
use App\UXor\OAuth\ProviderRegistry;
use PHPUnit\Framework\TestCase;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\HttpFoundation\Session\Session;
use Symfony\Component\HttpFoundation\Session\Storage\MockArraySessionStorage;
use Symfony\Component\Routing\Generator\UrlGenerator;
use Symfony\Component\Routing\RequestContext;
use Symfony\Component\Routing\Route;
use Symfony\Component\Routing\RouteCollection;
use Symfony\Component\Security\Core\Exception\CustomUserMessageAuthenticationException;

abstract class OAuthClientTestCase extends TestCase
{
    protected OAuthAttemptStore $attempts;
    protected UrlGenerator $urls;

    protected function setUp(): void
    {
        $request = new Request();
        $request->setSession(new Session(new MockArraySessionStorage()));
        $requests = new RequestStack();
        $requests->push($request);
        $this->attempts = new OAuthAttemptStore($requests);
        $routes = new RouteCollection();
        $routes->add('uxor_oauth_check', new Route('/oauth/{provider}/check'));
        $this->urls = new UrlGenerator($routes, new RequestContext('/app', 'GET', 'uxor.test', 'https'));
    }

    protected function client(ProviderInterface ...$providers): OAuthClient
    {
        return new OAuthClient(new ProviderRegistry($providers), $this->attempts, $this->urls);
    }

    protected function providerWithoutExchange(string $key): ProviderInterface
    {
        $provider = $this->createMock(ProviderInterface::class);
        $provider->method('key')->willReturn($key);
        $provider->expects(self::never())->method('exchange');

        return $provider;
    }

    /** @param array<string, mixed> $query */
    protected function callbackRequest(string $provider, array $query): Request
    {
        $request = new Request($query);
        $request->attributes->set('provider', $provider);

        return $request;
    }

    protected function assertRejected(OAuthClient $client, Request $request): void
    {
        try {
            $client->complete($request);
            self::fail('An invalid callback must not authenticate the user.');
        } catch (CustomUserMessageAuthenticationException $failure) {
            self::assertNotSame('', $failure->getMessageKey());
        }
    }
}
