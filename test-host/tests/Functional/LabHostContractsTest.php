<?php

declare(strict_types=1);

namespace App\Tests\Functional;

use App\AssetMapper\RecipeAssetMapper;
use App\OAuth\FixtureGrantStore;
use App\OAuth\FixtureIdentityStore;
use App\OAuth\FixtureSessionRecords;
use App\OAuth\MockProvider;
use App\UXor\OAuth\RemoteIdentity;
use Symfony\Bundle\FrameworkBundle\Test\WebTestCase;
use Symfony\Component\AssetMapper\AssetMapperInterface;
use Symfony\Component\AssetMapper\AssetMapperRepository;
use Symfony\Component\AssetMapper\MappedAsset;
use Symfony\Component\HttpFoundation\File\UploadedFile;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\HttpFoundation\Session\Session;
use Symfony\Component\HttpFoundation\Session\Storage\MockArraySessionStorage;
use Symfony\Component\Routing\Generator\UrlGeneratorInterface;

/**
 * Verifies host controller form submissions, preview rendering, typed OAuth fixture storage,
 * and cross-recipe AssetMapper prefix resolution.
 */
final class LabHostContractsTest extends WebTestCase
{
    public function testAutocompleteSubmissionHandlesMissingCustomerAndMultipleLanguages(): void
    {
        $client = self::createClient();
        $crawler = $client->request('GET', '/lab/autocomplete');
        self::assertResponseIsSuccessful();

        $token = $crawler->filter('input[name="autocomplete_fixture[_token]"]')->attr('value');
        self::assertIsString($token);

        $client->request('POST', '/lab/autocomplete', [
            'autocomplete_fixture' => [
                'country' => 'FR',
                'languages' => ['en', 'fr'],
                '_token' => $token,
            ],
        ]);
        self::assertResponseStatusCodeSame(303);
        $location = (string) $client->getResponse()->headers->get('Location');
        parse_str((string) parse_url($location, \PHP_URL_QUERY), $query);
        self::assertSame('FR; en,fr; -', $query['submitted'] ?? null);
    }

    public function testDropzoneFormHandlesEmptyAndMultipleAttachments(): void
    {
        $client = self::createClient();
        $crawler = $client->request('GET', '/lab/dropzone-form');
        self::assertResponseIsSuccessful();

        $token = $crawler->filter('input[name="upload_fixture[_token]"]')->attr('value');
        self::assertIsString($token);

        $client->request('POST', '/lab/dropzone-form', [
            'upload_fixture' => ['title' => 'Empty upload', '_token' => $token],
        ]);
        self::assertResponseStatusCodeSame(303);
        parse_str((string) parse_url((string) $client->getResponse()->headers->get('Location'), \PHP_URL_QUERY), $emptyQuery);
        self::assertSame('photo=; attachments=', $emptyQuery['submitted'] ?? null);

        $tmpA = tempnam(sys_get_temp_dir(), 'uxor_lab_a_');
        $tmpB = tempnam(sys_get_temp_dir(), 'uxor_lab_b_');
        self::assertIsString($tmpA);
        self::assertIsString($tmpB);
        try {
            file_put_contents($tmpA, 'first');
            file_put_contents($tmpB, 'second');
            $client->request('POST', '/lab/dropzone-form', [
                'upload_fixture' => ['title' => 'Two files', '_token' => $token],
            ], [
                'upload_fixture' => [
                    'attachments' => [
                        new UploadedFile($tmpA, 'a.txt', 'text/plain', null, true),
                        new UploadedFile($tmpB, 'b.txt', 'text/plain', null, true),
                    ],
                ],
            ]);
            self::assertResponseStatusCodeSame(303);
            parse_str((string) parse_url((string) $client->getResponse()->headers->get('Location'), \PHP_URL_QUERY), $multiQuery);
            self::assertSame('photo=; attachments=a.txt,b.txt', $multiQuery['submitted'] ?? null);
        } finally {
            if (is_file($tmpA)) {
                unlink($tmpA);
            }
            if (is_file($tmpB)) {
                unlink($tmpB);
            }
        }
    }

    public function testPreviewControllerRendersRecipeExample(): void
    {
        $client = self::createClient();
        $client->request('GET', '/preview/button/default?theme=dark');
        self::assertResponseIsSuccessful();
        self::assertStringContainsString('button / default', (string) $client->getResponse()->getContent());
    }

    public function testOAuthFixtureStorageHandlesEmptyPopulatedAndCorruptedSessionData(): void
    {
        $session = new Session(new MockArraySessionStorage());
        $request = new Request();
        $request->setSession($session);
        $requests = new RequestStack();
        $requests->push($request);

        $store = new FixtureIdentityStore($requests);
        $existing = $store->loadUserByIdentifier('oauth-fixture:existing');
        self::assertCount(3, $store->connected($existing));

        $created = $store->resolve(new RemoteIdentity('github', 'new-1', 'new@example.test', true, 'New User'));
        self::assertSame('oauth-fixture:github:new-1', $created->getUserIdentifier());

        // Corrupted/reset session payloads fall back safely instead of leaking untyped values.
        $session->set(FixtureSessionRecords::USERS, ['bad-entry' => 'not-an-array', 123 => ['email' => 'x', 'name' => 'y']]);
        self::assertSame([], FixtureSessionRecords::users($session));
        $session->set(FixtureGrantStore::AUTHORIZATIONS, 'corrupted');
        self::assertSame([], FixtureGrantStore::authorizations($session));

        $urls = $this->createStub(UrlGeneratorInterface::class);
        $urls->method('generate')->willReturnCallback(static function (string $route, array $params): string {
            return \is_string($params['ticket'] ?? null) ? $params['ticket'] : '';
        });
        $provider = new MockProvider('github', $requests, $urls);
        $ticket = $provider->authorizationUrl('state-1', 'verifier-1', 'nonce-1', 'https://app.example/cb');
        self::assertNotSame('', $ticket);
        $redirect = $provider->finish($ticket, true, 'standard');
        parse_str((string) parse_url($redirect, \PHP_URL_QUERY), $query);
        self::assertIsString($query['code'] ?? null);
        $identity = $provider->exchange($query['code'], 'verifier-1', 'nonce-1', 'https://app.example/cb');
        self::assertSame('ada-github', $identity->subject);
    }

    public function testRecipeAssetMapperResolvesCrossRecipeImportsWithEmptyAndNamedPrefixes(): void
    {
        $root = sys_get_temp_dir().'/uxor-mapper-'.bin2hex(random_bytes(6));
        mkdir($root.'/plain/lib', 0o777, true);
        mkdir($root.'/named/lib', 0o777, true);
        $plainTarget = $root.'/plain/lib/shared.js';
        $namedTarget = $root.'/named/lib/shared.js';
        file_put_contents($plainTarget, 'export const a = 1;');
        file_put_contents($namedTarget, 'export const b = 2;');

        try {
            $repo = new AssetMapperRepository([$root.'/plain' => '', $root.'/named' => '@pkg/ui'], $root);
            $plainAsset = new MappedAsset('lib/shared.js', $plainTarget);
            $namedAsset = new MappedAsset('@pkg/ui/lib/shared.js', $namedTarget);

            $inner = $this->createStub(AssetMapperInterface::class);
            $inner->method('getAssetFromSourcePath')->willReturn(null);
            $inner->method('getAsset')->willReturnMap([
                ['lib/shared.js', $plainAsset],
                ['@pkg/ui/lib/shared.js', $namedAsset],
            ]);

            $mapper = new RecipeAssetMapper($inner, $repo);
            self::assertSame($plainAsset, $mapper->getAssetFromSourcePath($plainTarget));
            self::assertSame($namedAsset, $mapper->getAssetFromSourcePath($namedTarget));
            self::assertNull($mapper->getAssetFromSourcePath($root.'/outside.js'));
        } finally {
            unlink($plainTarget);
            unlink($namedTarget);
            rmdir($root.'/plain/lib');
            rmdir($root.'/plain');
            rmdir($root.'/named/lib');
            rmdir($root.'/named');
            rmdir($root);
        }
    }
}
