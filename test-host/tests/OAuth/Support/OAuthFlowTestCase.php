<?php

declare(strict_types=1);

namespace App\Tests\OAuth\Support;

use Symfony\Bundle\FrameworkBundle\KernelBrowser;
use Symfony\Bundle\FrameworkBundle\Test\WebTestCase;
use Symfony\Component\DomCrawler\Crawler;

abstract class OAuthFlowTestCase extends WebTestCase
{
    protected function start(KernelBrowser $client, string $provider): Crawler
    {
        $client->request('GET', '/oauth/'.$provider.'/start');
        self::assertResponseRedirects();

        $page = $client->followRedirect();
        self::assertResponseIsSuccessful();

        return $page;
    }

    protected function consent(KernelBrowser $client, Crawler $page, string $scenario = 'standard', bool $approve = true): void
    {
        self::assertResponseIsSuccessful();
        $form = $page->selectButton($approve ? 'Continue as Ada' : 'Cancel sign-in')->form();
        $form['form[scenario]'] = $scenario;
        $client->submit($form);
        self::assertResponseRedirects();
    }

    protected function signIn(KernelBrowser $client, string $provider, string $scenario = 'standard'): void
    {
        $this->consent($client, $this->start($client, $provider), $scenario);
        $client->followRedirect();
        self::assertResponseRedirects('/oauth-fixture/account');
        $client->followRedirect();
        self::assertResponseIsSuccessful();
    }
}
