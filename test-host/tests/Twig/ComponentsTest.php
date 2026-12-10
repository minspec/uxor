<?php

namespace App\Tests\Twig;

use App\Tests\Snapshot\Html5Driver;
use PHPUnit\Framework\Attributes\DataProvider;
use Spatie\Snapshots\MatchesSnapshots;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;
use Symfony\Component\Form\Extension\Core\Type\FormType;
use Symfony\Component\Form\Extension\Core\Type\TextType;
use Symfony\Component\Form\FormError;
use Symfony\Component\Form\FormFactoryInterface;
use Symfony\Component\HttpFoundation\Request;
use Symfony\UX\TwigComponent\Test\InteractsWithTwigComponents;
use Symfony\UX\TwigComponent\Test\RenderedComponent;

/**
 * Recipes rendered through the test host's Twig, as an app renders them (the templates tools/sync-test-host copies). Each
 * rendering is compared with a snapshot in __snapshots__/: a change in a recipe's markup shows in the diff of its
 * snapshot. Write the missing snapshots with `bin/phpunit`, rewrite changed ones with UPDATE_SNAPSHOTS=true, and
 * review them like any other change; CI sets CREATE_SNAPSHOTS=false, so a missing snapshot fails there.
 */
final class ComponentsTest extends KernelTestCase
{
    use InteractsWithTwigComponents;
    use MatchesSnapshots;

    public function testBadge(): void
    {
        $rendered = $this->renderTwigComponent('Badge', ['variant' => 'success', 'shape' => 'pill', 'class' => 'ms-2'], 'Paid');

        $badge = $rendered->crawler()->filter('div');
        self::assertCount(1, $badge);
        self::assertSame('Paid', trim($badge->text()));
        // tailwind_classes merges the class prop into the variant's classes
        self::assertStringContainsString('ms-2', (string) $badge->attr('class'));
        self::assertStringContainsString('rounded-full', (string) $badge->attr('class'));
        $this->assertMatchesSnapshot($rendered->toString(), new Html5Driver());
    }

    public function testABadgeTagNotInItsListRendersADiv(): void
    {
        $rendered = $this->renderTwigComponent('Badge', ['as' => 'SCRIPT'], 'x');

        self::assertCount(0, $rendered->crawler()->filter('script'));
        self::assertCount(1, $rendered->crawler()->filter('div'));
    }

    public function testACalendarDayShowsItsNumberAsTheBrowserWritesIt(): void
    {
        // the server writes a day as the controller does (Intl's `{day: 'numeric'}`), before any script: Korean "19일",
        // as the button's name has it ("2026년 10월 19일 월요일"), Czech "19.", Lithuanian "05"; Cyrillic Bosnian and English "19"
        $days = ['ko' => '19일', 'ko-KR' => '19일', 'cs' => '19.', 'zh_Hant_TW' => '19日', 'lt' => '05', 'bs_Cyrl' => '19', 'en' => '19'];
        foreach ($days as $locale => $day) {
            $date = 'lt' === $locale ? '2026-10-05' : '2026-10-19';
            $rendered = $this->renderTwigComponent('Calendar', ['locale' => $locale, 'month' => '2026-10-01', 'today' => '2026-10-01']);
            $button = $rendered->crawler()->filter(\sprintf('button[data-day="%s"]', $date));
            self::assertSame($day, trim($button->text()), $locale);
            if (str_starts_with($locale, 'ko')) {
                self::assertStringContainsString($day, (string) $button->attr('aria-label'), $locale);
            }
        }
    }

    public function testBreadcrumb(): void
    {
        // a component with parts: a template in the `<twig:…>` syntax, as a page writes it
        $html = self::getContainer()->get('twig')->createTemplate(<<<'TWIG'
            <twig:Breadcrumb>
                <twig:Breadcrumb:Item href="/">Home</twig:Breadcrumb:Item>
                <twig:Breadcrumb:Item href="/projects">Projects</twig:Breadcrumb:Item>
                <twig:Breadcrumb:Item>UXor</twig:Breadcrumb:Item>
            </twig:Breadcrumb>
            TWIG)->render();
        $rendered = new RenderedComponent($html);

        self::assertSame(['/', '/projects'], $rendered->crawler()->filter('a')->extract(['href']));
        self::assertSame('UXor', trim($rendered->crawler()->filter('[aria-current="page"]')->text()));
        $this->assertMatchesSnapshot($html, new Html5Driver());
    }

    /**
     * @return iterable<string, array{string, string}>
     */
    public static function links(): iterable
    {
        yield 'relative' => ['/orders?page=2', '/orders?page=2'];
        yield 'https' => ['https://example.com/', 'https://example.com/'];
        yield 'javascript' => ['javascript:alert(1)', '#'];
        yield 'javascript, mixed case after a tab and spaces' => ["\t  JaVa\tScRiPt:alert(1)", '#'];
        yield 'data' => ['data:text/html,<script>alert(1)</script>', '#'];
    }

    /**
     * @return iterable<string, array{string, array<string, mixed>}>
     */
    public static function attributeBags(): iterable
    {
        $hostile = ['ONCLICK' => 'x()', ' onfocus' => 'x()', 'HREF' => 'javascript:alert(1)', 'FormAction' => " JaVa\tScRiPt:alert(1)", 'Src' => 'data:image/svg+xml,x', 'srcset' => 'x.png 1x', 'Ping' => '/t'];
        foreach (['Button' => ['as' => 'a'], 'Button as button' => [], 'Badge' => ['as' => 'a'], 'Dropdown:Item' => [], 'Avatar:GroupCount' => ['as' => 'a'], 'Avatar:Image' => [], 'Input' => ['type' => 'submit']] as $name => $props) {
            yield $name => [explode(' ', $name)[0], $props + $hostile];
        }
    }

    /**
     * The attributes given to a component, read as a browser reads their names (in any case): no `on…`, `srcset` or
     * `ping`; `href` and `formaction` with an unsafe scheme render `#`, such a `src` renders nothing.
     *
     * @param array<string, mixed> $props
     */
    #[DataProvider('attributeBags')]
    public function testAComponentChecksTheUrlAndHandlerAttributesGivenInAnyCase(string $component, array $props): void
    {
        $html = $this->renderTwigComponent($component, $props, 'x')->toString();
        $document = new \DOMDocument();
        @$document->loadHTML('<!doctype html><body>'.$html);
        $found = [];
        foreach ((new \DOMXPath($document))->query('//body//*') ?: [] as $element) {
            \assert($element instanceof \DOMElement);
            foreach ($element->attributes as $attribute) {
                $name = strtolower(ltrim(html_entity_decode($attribute->name), "\x00..\x20"));
                if (str_starts_with($name, 'on') || \in_array($name, ['srcset', 'ping', 'src'], true)
                    || (\in_array($name, ['href', 'formaction'], true) && '#' !== $attribute->value)) {
                    $found[] = $attribute->name.'="'.$attribute->value.'"';
                }
            }
        }

        self::assertSame([], $found, $html);
    }

    #[DataProvider('links')]
    public function testABreadcrumbLinkKeepsOnlyAllowedSchemes(string $href, string $expected): void
    {
        $rendered = $this->renderTwigComponent('Breadcrumb:Item', ['href' => $href], 'Level');

        self::assertSame($expected, $rendered->crawler()->filter('a')->attr('href'));
    }

    public function testANavMenuRenderedTwiceGivesEachSubmenuItsOwnId(): void
    {
        // the same items in two menus, as the navbar and the drawer render them; the page's own variables (`name`,
        // `route`, `active`, `id`) must not reach the parts
        $items = <<<'TWIG'
            <twig:NavMenu:Link href="/">Home</twig:NavMenu:Link>
            <twig:NavMenu:Submenu label="Our Products">
                <twig:NavMenu:Link href="/products">All products</twig:NavMenu:Link>
                <twig:NavMenu:Submenu label="Integrations">
                    <twig:NavMenu:Link href="javascript:alert(1)">Slack</twig:NavMenu:Link>
                </twig:NavMenu:Submenu>
                <twig:NavMenu:Submenu label="More" name="tools">
                    <twig:NavMenu:Link href="/tools" :active="true">Tools</twig:NavMenu:Link>
                </twig:NavMenu:Submenu>
            </twig:NavMenu:Submenu>
            TWIG;
        $html = self::getContainer()->get('twig')->createTemplate(
            '<twig:NavMenu id="site">'.$items.'</twig:NavMenu><twig:NavMenu id="drawer" orientation="vertical">'.$items.'</twig:NavMenu>'
        )->render(['name' => 'page', 'route' => 'app_page', 'active' => true, 'id' => 'outer']);
        $rendered = new RenderedComponent($html);
        $crawler = $rendered->crawler();

        $ids = ['site-our-products', 'site-our-products-integrations', 'site-our-products-tools', 'drawer-our-products', 'drawer-our-products-integrations', 'drawer-our-products-tools'];
        self::assertSame($ids, $crawler->filter('ul[id]')->extract(['id']));
        self::assertSame($ids, $crawler->filter('button')->extract(['aria-controls']));
        self::assertSame(['false'], array_values(array_unique($crawler->filter('button')->extract(['aria-expanded']))));
        self::assertSame(['horizontal', 'vertical'], $crawler->filter('[data-controller="uxor-nav-menu"]')->extract(['data-uxor-nav-menu-orientation-value']));
        // only the link given `active` is current; a rejected scheme renders `#`
        self::assertSame(['Tools', 'Tools'], $crawler->filter('a[aria-current="page"]')->each(static fn ($link) => trim($link->text())));
        self::assertSame(['#', '#'], $crawler->filterXPath('//a[normalize-space()="Slack"]')->extract(['href']));
        $this->assertMatchesSnapshot($html, new Html5Driver());
    }

    public function testASectionNavIsANavigationListOfLinksMarkingTheCurrentSection(): void
    {
        // the page of the route `app_settings_account`, as the router leaves it on the request
        self::getContainer()->get('request_stack')->push(new Request(attributes: ['_route' => 'app_settings_account']));

        $html = self::getContainer()->get('twig')->createTemplate(<<<'TWIG'
            <twig:SectionNav label="Settings" orientation="sideways">
                <twig:SectionNav:Item href="/settings/profile" route="app_settings_profile">Profile</twig:SectionNav:Item>
                <twig:SectionNav:Item href="/settings/account" route="app_settings_account">Account</twig:SectionNav:Item>
                <twig:SectionNav:Item href="/settings/billing" route="app_settings_account" :active="false">Billing</twig:SectionNav:Item>
                <twig:SectionNav:Item href="/settings/security" :active="true">Security</twig:SectionNav:Item>
                <twig:SectionNav:Item href="/settings/team">Team</twig:SectionNav:Item>
                <twig:SectionNav:Item :href="hostile">Hostile</twig:SectionNav:Item>
            </twig:SectionNav>
            TWIG)->render(['hostile' => " JaVa\tScRiPt:alert(1)"]);
        $crawler = (new RenderedComponent($html))->crawler();

        $nav = $crawler->filter('nav');
        self::assertSame('Settings', $nav->attr('aria-label'));
        self::assertSame('uxor-section-nav', $nav->attr('data-controller'));
        // an orientation it does not know is the responsive one
        self::assertStringContainsString('lg:flex-col', (string) $crawler->filter('nav > ul')->attr('class'));
        self::assertCount(6, $crawler->filter('nav > ul > li > a'));
        self::assertSame(['/settings/profile', '/settings/account', '/settings/billing', '/settings/security', '/settings/team', '#'], $crawler->filter('a')->extract(['href']));
        // the current route marks Account, `active` overrides the route either way; only an item with neither is
        // left to the controller, which compares the URL's path
        self::assertSame(['Account', 'Security'], $crawler->filter('a[aria-current="page"]')->each(static fn ($link) => trim($link->text())));
        self::assertSame(['Team', 'Hostile'], $crawler->filter('a[data-section-nav-match-url]')->each(static fn ($link) => trim($link->text())));
        $this->assertMatchesSnapshot($html, new Html5Driver());
    }

    public function testDashboardHomeScopesCasePreservingOrderKeysAndRequiresRevisionForChangeCue(): void
    {
        $orders = [
            ['key' => 'PO-7', 'id' => 'PO-7', 'customer' => 'Ada', 'status' => 'paid', 'total' => '$10', 'revision' => 2, 'changed' => true],
            ['key' => 'po-7', 'id' => 'po-7', 'customer' => 'Grace', 'status' => 'pending', 'total' => '$20', 'changed' => true],
            ['id' => 'A/B', 'customer' => 'Linus', 'status' => 'refunded', 'total' => '$30', 'revision' => 1, 'changed' => true],
        ];

        $html = self::getContainer()->get('twig')->createTemplate(
            '<twig:DashboardHome idPrefix="eu" :orders="orders" /><twig:DashboardHome idPrefix="us" :orders="orders" />'
        )->render(['orders' => $orders]);
        $crawler = (new RenderedComponent($html))->crawler();

        // Explicit keys are scoped per dashboard instance and preserve case; unkeyed rows emit no fabricated positional id.
        self::assertSame(
            ['eu-order-PO-7', 'eu-order-po-7', 'us-order-PO-7', 'us-order-po-7'],
            $crawler->filter('tbody tr[id]')->extract(['id']),
        );
        self::assertCount(6, $crawler->filter('tbody tr'));

        // Only rows with BOTH a valid key and an explicit revision wire uxor-change-cue (`changed`-only and unkeyed rows do not).
        self::assertSame(
            ['eu-order-PO-7', 'us-order-PO-7'],
            $crawler->filter('[data-controller="uxor-change-cue"]')->extract(['data-uxor-change-cue-key-value']),
        );
        self::assertSame(
            ['2', '2'],
            $crawler->filter('[data-controller="uxor-change-cue"]')->extract(['data-uxor-change-cue-revision-value']),
        );
    }

    public function testEveryFormBlockRendersRootAndFieldErrorsOnceWithUniqueIds(): void
    {
        $factory = self::getContainer()->get(\Symfony\Component\Form\FormFactoryInterface::class);
        $twig = self::getContainer()->get('twig');

        foreach (\App\Kit\PreviewForms::formBlocks() as $recipe => $spec) {
            $form = $factory->create($spec['formType'], null, ['csrf_protection' => false]);
            $form->addError(new \Symfony\Component\Form\FormError('Root CSRF failure.'));
            foreach ($form->all() as $child) {
                $child->addError(new \Symfony\Component\Form\FormError('Field invalid.'));
                break;
            }

            $extraProps = isset($spec['props']) ? ' '.$spec['props'] : '';
            $html = $twig->createTemplate(sprintf('<twig:%s :form="form"%s />', $spec['component'], $extraProps))
                ->render(['form' => $form->createView()]);
            if ($spec['rootErrors']) {
                self::assertSame(1, substr_count($html, 'Root CSRF failure.'), sprintf('%s (%s) must render root form errors exactly once', $spec['component'], $recipe));
            }
            self::assertSame(1, substr_count($html, 'Field invalid.'), sprintf('%s (%s) must render child field errors exactly once', $spec['component'], $recipe));

            $ids = (new RenderedComponent($html))->crawler()->filter('[id]')->extract(['id']);
            self::assertSame($ids, array_values(array_unique($ids)), sprintf('%s (%s) must not emit duplicate element IDs with form errors', $spec['component'], $recipe));
        }
    }

    public function testFormPageRendersRootFormErrorsOnceInCustomFieldLayout(): void
    {
        $factory = self::getContainer()->get(FormFactoryInterface::class);
        $twig = self::getContainer()->get('twig');

        $form = $factory->createBuilder(FormType::class, null, ['csrf_protection' => false])
            ->add('name', TextType::class)
            ->getForm();
        $form->addError(new FormError('Invalid CSRF token.'));

        $customHtml = $twig->createTemplate(
            '<twig:FormPage :form="form" title="Edit workspace"><twig:block name="fields">{{ form_row(form.name) }}</twig:block></twig:FormPage>'
        )->render(['form' => $form->createView()]);
        self::assertSame(1, substr_count($customHtml, 'Invalid CSRF token.'), 'custom-fields FormPage layout must render root form errors exactly once');
    }

    public function testNotificationCenterHandlesNonNumericUnreadCountAndUserMenuWiresCsrfProtection(): void
    {
        $twig = self::getContainer()->get('twig');

        $notifHtml = $twig->createTemplate(
            '<twig:NotificationCenter id="nc-test" :open="true" unreadCount="" :items="[{title: \'Deployed\', unread: true}]" />'
        )->render();
        $notifCrawler = (new RenderedComponent($notifHtml))->crawler();
        self::assertSame('(Unread)', trim($notifCrawler->filter('.sr-only')->text()));

        $explicitCountHtml = $twig->createTemplate(
            '<twig:NotificationCenter id="nc-explicit" :open="true" :unreadCount="3" markAllReadAction="/read-all" markAllReadToken="tok" />'
        )->render();
        self::assertStringContainsString('Notifications (3 unread)', $explicitCountHtml);
        self::assertStringContainsString('action="/read-all"', $explicitCountHtml);

        $userHtml = $twig->createTemplate(
            '<twig:UserMenu id="um-test" name="Ada Lovelace" logoutAction="/logout" logoutToken="tok" />'
        )->render();
        $userCrawler = (new RenderedComponent($userHtml))->crawler();
        self::assertSame('button', $userCrawler->filter('[data-uxor-dropdown-target="trigger"]')->attr('type'));
        self::assertSame('csrf-protection', $userCrawler->filter('form input[type="hidden"]')->attr('data-controller'));
    }

    public function testApiTokensUsesEphemeralRevealWithoutDuplicatingSecret(): void
    {
        $secret = 'ux_live_once_only_secret_987654';
        $html = self::getContainer()->get('twig')->createTemplate(
            '<twig:ApiTokens idPrefix="tok-test" :createdToken="secret" />'
        )->render(['secret' => $secret]);
        $crawler = (new RenderedComponent($html))->crawler();

        $reveal = $crawler->filter('[role="region"][aria-labelledby="tok-test-created-token-title"][data-controller="uxor-ephemeral"]');
        self::assertCount(1, $reveal, 'one-time token reveal container must be a labelled non-live region wiring uxor-ephemeral');
        self::assertNull($reveal->attr('aria-live'), 'ephemeral reveal container must not be an ARIA live region');
        self::assertCount(0, $crawler->filter('[data-turbo-temporary]'), 'must not use banned data-turbo-temporary');

        $statusTitle = $reveal->filter('#tok-test-created-token-title[role="status"]');
        self::assertCount(1, $statusTitle, 'generic token-created heading must carry role="status" separately from the secret');
        self::assertStringNotContainsString($secret, $statusTitle->text(), 'status live region must never include the plaintext secret');

        $tokenCode = $reveal->filter('code#tok-test-created-token');
        self::assertSame($secret, trim($tokenCode->text()));
        self::assertNull(
            $tokenCode->closest('[role="status"], [role="alert"], [aria-live]'),
            'plaintext secret must never descend from a live region'
        );
        self::assertSame('#tok-test-created-token', $reveal->filter('[data-uxor-copy-button-target-value]')->attr('data-uxor-copy-button-target-value'));
        self::assertCount(0, $reveal->filter('[data-uxor-copy-button-value-value]'), 'must not duplicate the plaintext secret in a CopyButton data attribute');
    }

    public function testTier2AuthAndSettingsStructuralContracts(): void
    {
        $twig = self::getContainer()->get('twig');

        // ResetPasswordForm renders expired state cleanly when form is omitted (null).
        $expiredHtml = $twig->createTemplate(
            '<twig:ResetPasswordForm :invalidToken="true" requestAgainHref="/forgot" />'
        )->render();
        self::assertStringContainsString('Request a new link', $expiredHtml);
        self::assertStringNotContainsString('<form', $expiredHtml);

        // VerifyEmail wires csrf-protection onto logout token hidden input.
        $verifyHtml = $twig->createTemplate(
            '<twig:VerifyEmail logoutAction="/logout" logoutToken="tok" />'
        )->render();
        $verifyCrawler = (new RenderedComponent($verifyHtml))->crawler();
        self::assertSame('csrf-protection', $verifyCrawler->filter('form[action="/logout"] input[type="hidden"]')->attr('data-controller'));

        // SettingsNotifications emits hidden value="0" ONLY for enabled switches, links labels & descriptions, and omits form when empty.
        $notifHtml = $twig->createTemplate(
            '<twig:SettingsNotifications idPrefix="sn" action="/save" token="tok" :groups="[{title: \'Alerts\', items: [{name: \'enabled_pref\', label: \'Enabled\', description: \'Desc\', checked: true}, {name: \'locked_pref\', label: \'Locked\', checked: true, disabled: true}]}]" />'
        )->render();
        $notifCrawler = (new RenderedComponent($notifHtml))->crawler();
        self::assertCount(1, $notifCrawler->filter('input[type="hidden"][name="enabled_pref"][value="0"]'));
        self::assertCount(0, $notifCrawler->filter('input[type="hidden"][name="locked_pref"]'));
        self::assertSame('sn-1-1', $notifCrawler->filter('label[for="sn-1-1"]')->attr('for'));
        self::assertSame('sn-1-1-desc', $notifCrawler->filter('input#sn-1-1')->attr('aria-describedby'));

        $emptyNotifHtml = $twig->createTemplate(
            '<twig:SettingsNotifications action="/save" token="tok" :groups="[]" />'
        )->render();
        self::assertStringNotContainsString('<form', $emptyNotifHtml);
    }

    public function testPricingTableUsesBrandVariantAndBottomAlignedCta(): void
    {
        $html = self::getContainer()->get('twig')->createTemplate('<twig:PricingTable :plans="plans" />')->render([
            'plans' => [
                ['name' => 'Starter', 'price' => '$0', 'features' => [], 'ctaLabel' => 'Start free', 'ctaHref' => '/signup'],
                ['name' => 'Pro', 'price' => '$29', 'featured' => true, 'features' => ['Unlimited'], 'ctaLabel' => 'Start Pro', 'ctaHref' => '/signup?plan=pro'],
            ],
        ]);
        $crawler = (new RenderedComponent($html))->crawler();
        $links = $crawler->filter('a');
        self::assertCount(2, $links);
        self::assertStringContainsString('border-default', (string) $links->eq(0)->attr('class'), 'ordinary pricing CTA uses outline button styling');
        self::assertStringContainsString('mt-auto', (string) $links->eq(0)->attr('class'), 'pricing CTA pins to bottom even with empty features');
        self::assertStringContainsString('bg-brand', (string) $links->eq(1)->attr('class'), 'featured pricing CTA uses brand primary button styling');
    }

    public function testTier1AndTier3BlockBranchesAndStateContracts(): void
    {
        $twig = self::getContainer()->get('twig');

        // DangerZone: method override renders hidden _method input; confirmLabel propagates past ConfirmDialog; disabled omits form and token and links reason.
        $dzActive = (new RenderedComponent($twig->createTemplate(
            '<twig:DangerZone id="dz-del" action="/workspaces/1" token="csrf-dz" method="DELETE" confirmLabel="Purge workspace" />'
        )->render()))->crawler();
        self::assertSame('/workspaces/1', $dzActive->filter('form[method="post"]')->attr('action'));
        self::assertSame('csrf-dz', $dzActive->filter('input[type="hidden"][name="_token"]')->attr('value'));
        self::assertSame('DELETE', $dzActive->filter('input[type="hidden"][name="_method"]')->attr('value'));
        self::assertSame('Purge workspace', trim($dzActive->filter('form[method="post"] button[type="submit"]')->text()));

        $dzDisabled = (new RenderedComponent($twig->createTemplate(
            '<twig:DangerZone id="dz-off" action="/workspaces/1" token="csrf-dz" :disabled="true" disabledReason="Cancel plan first." />'
        )->render()))->crawler();
        self::assertCount(0, $dzDisabled->filter('form, input[type="hidden"]'));
        self::assertSame('dz-off-reason', $dzDisabled->filter('button[disabled]')->attr('aria-describedby'));
        self::assertSame('Cancel plan first.', trim($dzDisabled->filter('#dz-off-reason')->text()));

        // ResourceIndex: empty state falls back to createHref/createLabel and renders breadcrumbs.
        $riEmpty = (new RenderedComponent($twig->createTemplate(
            '<twig:ResourceIndex title="Projects" createLabel="New project" createHref="/projects/new" :empty="true" :breadcrumbs="[{label: \'Home\', href: \'/\'}, {label: \'Projects\'}]" />'
        )->render()))->crawler();
        self::assertSame('/', $riEmpty->filter('nav[aria-label="Breadcrumb"] a')->attr('href'));
        self::assertCount(2, $riEmpty->filter('a[href="/projects/new"]'), 'header create CTA and empty-state fallback CTA both target createHref');

        // ResourceDetail: read-only omits Edit link; editHref renders it alongside details list.
        $rdReadOnly = (new RenderedComponent($twig->createTemplate(
            '<twig:ResourceDetail title="Order #42" :details="[{label: \'Total\', value: \'$99\'}]" />'
        )->render()))->crawler();
        self::assertCount(0, $rdReadOnly->filter('a'));
        self::assertStringContainsString('$99', $rdReadOnly->text());

        $rdEdit = (new RenderedComponent($twig->createTemplate(
            '<twig:ResourceDetail title="Order #42" editHref="/orders/42/edit" editLabel="Edit order" />'
        )->render()))->crawler();
        self::assertSame('/orders/42/edit', $rdEdit->filter('a')->attr('href'));
        self::assertSame('Edit order', trim($rdEdit->filter('a')->text()));

        // TeamMembers: readOnly omits all forms and shares one reason; empty roles hides select; cannotRemove wires per-row reason and contextual aria-label.
        $tmReadOnly = (new RenderedComponent($twig->createTemplate(
            '<twig:TeamMembers idPrefix="tm-ro" :readOnly="true" readOnlyReason="Managed by SSO." inviteAction="/invite" inviteToken="tok" :members="[{name: \'Ada\', email: \'ada@example.com\', role: \'Owner\', removeAction: \'/rm\', removeToken: \'tok\'}]" :invitations="[{email: \'bob@example.com\', role: \'Member\', cancelAction: \'/cancel\', cancelToken: \'tok\'}]" />'
        )->render()))->crawler();
        self::assertCount(0, $tmReadOnly->filter('form, input[type="hidden"]'));
        self::assertCount(1, $tmReadOnly->filter('#tm-ro-readonly-reason'));
        self::assertSame('tm-ro-readonly-reason', $tmReadOnly->filter('button[disabled]')->attr('aria-describedby'));

        $tmEditable = (new RenderedComponent($twig->createTemplate(
            '<twig:TeamMembers idPrefix="tm-ed" inviteAction="/invite" inviteToken="tok" :roles="[]" :members="[{name: \'Ada\', email: \'ada@example.com\', role: \'Owner\', cannotRemove: true, cannotRemoveReason: \'Last owner.\'}]" />'
        )->render()))->crawler();
        self::assertCount(0, $tmEditable->filter('select'), 'empty roles list hides role select');
        self::assertSame('Remove Ada', $tmEditable->filter('button[disabled]')->attr('aria-label'));
        self::assertSame('Last owner.', trim($tmEditable->filter('#tm-ed-member-reason-1')->text()));

        // BillingOverview: empty invoices renders EmptyState; populated invoices wrap table in scroll region with contextual PDF labels.
        $boEmpty = (new RenderedComponent($twig->createTemplate(
            '<twig:BillingOverview :invoices="[]" emptyInvoicesTitle="No bills yet" />'
        )->render()))->crawler();
        self::assertStringContainsString('No bills yet', $boEmpty->text());
        self::assertCount(0, $boEmpty->filter('table'));

        $boPopulated = (new RenderedComponent($twig->createTemplate(
            '<twig:BillingOverview :invoices="[{number: \'INV-99\', date: \'Jan 1\', amount: \'$49\', status: \'Paid\', downloadHref: \'/inv/99.pdf\'}]" />'
        )->render()))->crawler();
        self::assertCount(1, $boPopulated->filter('[role="region"][tabindex="0"] table'));
        self::assertSame('Download PDF for INV-99', $boPopulated->filter('a[href="/inv/99.pdf"]')->attr('aria-label'));

        // OnboardingChecklist: progress math for empty (0%), partial (50%), complete (100%), and omitted dismiss form.
        $ocEmpty = (new RenderedComponent($twig->createTemplate('<twig:OnboardingChecklist :steps="[]" />')->render()))->crawler();
        self::assertCount(0, $ocEmpty->filter('form, [role="progressbar"]'));

        $ocHalf = (new RenderedComponent($twig->createTemplate(
            '<twig:OnboardingChecklist :steps="[{title: \'One\', completed: true}, {title: \'Two\', completed: false}]" />'
        )->render()))->crawler();
        self::assertSame('50', $ocHalf->filter('[role="progressbar"]')->attr('aria-valuenow'));
        self::assertCount(0, $ocHalf->filter('form'));

        $ocDone = (new RenderedComponent($twig->createTemplate(
            '<twig:OnboardingChecklist :steps="[{title: \'One\', completed: true}, {title: \'Two\', completed: true}]" dismissAction="/dismiss" dismissToken="tok" />'
        )->render()))->crawler();
        self::assertSame('100', $ocDone->filter('[role="progressbar"]')->attr('aria-valuenow'));
        self::assertCount(1, $ocDone->filter('form[action="/dismiss"] input[type="hidden"][value="tok"]'));

        // FaqSection: two default instances on one page generate distinct trigger/panel IDs.
        $faqPair = (new RenderedComponent($twig->createTemplate(
            '<twig:FaqSection :items="[{question: \'Q1?\', answer: \'A1\'}]" /><twig:FaqSection :items="[{question: \'Q2?\', answer: \'A2\'}]" />'
        )->render()))->crawler();
        $ids = array_values(array_filter($faqPair->filter('[id]')->extract(['id'])));
        self::assertCount(\count(array_unique($ids)), $ids, 'two FaqSection instances must not collide on generated IDs');
        self::assertGreaterThanOrEqual(4, \count($ids));
    }

    public function testAccordionItemIdsStayUniqueForDistinctValues(): void
    {
        $twig = self::getContainer()->get('twig');
        $values = [
            'shipping-cost',
            'shipping cost',
            'shipping_cost',
            'shipping_20cost',
            'shipping.cost',
            'shipping~cost',
            'shipping%20cost',
        ];
        $items = implode('', array_map(
            static fn (string $v): string => \sprintf(
                '<twig:Accordion:Item value="%s"><twig:Accordion:Trigger>%s</twig:Accordion:Trigger><twig:Accordion:Content>Body</twig:Accordion:Content></twig:Accordion:Item>',
                htmlspecialchars($v, \ENT_QUOTES),
                htmlspecialchars($v, \ENT_QUOTES),
            ),
            $values,
        ));
        $crawler = (new RenderedComponent($twig->createTemplate('<twig:Accordion idPrefix="acc">'.$items.'</twig:Accordion>')->render()))->crawler();

        $triggers = $crawler->filter('button[data-uxor-accordion-target="trigger"]');
        $panels = $crawler->filter('[data-uxor-accordion-target="panel"]');
        self::assertCount(\count($values), $triggers);
        self::assertCount(\count($values), $panels);

        $triggerIds = $triggers->extract(['id']);
        $panelIds = $panels->extract(['id']);
        self::assertCount(\count($values), array_unique($triggerIds), 'distinct Accordion item values must produce unique trigger IDs');
        self::assertCount(\count($values), array_unique($panelIds), 'distinct Accordion item values must produce unique panel IDs');
        self::assertSame('acc-shipping-cost-trigger', $triggerIds[0], 'ordinary slug values keep readable IDs');
        self::assertSame('acc-shipping-cost-panel', $panelIds[0]);
        foreach ($triggerIds as $i => $triggerId) {
            self::assertMatchesRegularExpression('/^[A-Za-z0-9_-]+$/', (string) $triggerId);
            self::assertMatchesRegularExpression('/^[A-Za-z0-9_-]+$/', (string) $panelIds[$i]);
            self::assertSame($panelIds[$i], $triggers->eq($i)->attr('aria-controls'));
            self::assertSame($triggerId, $panels->eq($i)->attr('aria-labelledby'));
        }
    }

    public function testResourceIndexSkipsContentSlotEvaluationWhenEmpty(): void
    {
        $twig = self::getContainer()->get('twig');
        $html = $twig->createTemplate(
            '<twig:ResourceIndex title="Projects" :empty="true" emptyTitle="No projects">'
            .'<twig:block name="content">{{ items[0].name }}</twig:block>'
            .'</twig:ResourceIndex>'
        )->render(['items' => []]);

        self::assertStringContainsString('No projects', $html);
    }
}
