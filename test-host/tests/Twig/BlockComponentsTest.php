<?php

namespace App\Tests\Twig;

use App\Kit\PreviewForms;
use App\Tests\Support\FixtureValues;
use App\Tests\Support\HostServices;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;
use Symfony\Component\Form\Extension\Core\Type\FormType;
use Symfony\Component\Form\Extension\Core\Type\TextType;
use Symfony\Component\Form\FormError;
use Symfony\Component\Form\FormFactoryInterface;
use Symfony\UX\TwigComponent\Test\RenderedComponent;

/**
 * Structural, state-branch, CSRF, ephemeral-reveal, and form-error contracts across the shipped page and settings
 * block recipes.
 */
final class BlockComponentsTest extends KernelTestCase
{
    use HostServices;

    public function testDashboardHomeScopesCasePreservingOrderKeysAndRequiresRevisionForChangeCue(): void
    {
        $orders = [
            ['key' => 'PO-7', 'id' => 'PO-7', 'customer' => 'Ada', 'status' => 'paid', 'total' => '$10', 'revision' => 2, 'changed' => true],
            ['key' => 'po-7', 'id' => 'po-7', 'customer' => 'Grace', 'status' => 'pending', 'total' => '$20', 'changed' => true],
            ['id' => 'A/B', 'customer' => 'Linus', 'status' => 'refunded', 'total' => '$30', 'revision' => 1, 'changed' => true],
        ];

        $html = self::hostTwig()->createTemplate(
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
        $factory = self::getContainer()->get(FormFactoryInterface::class);
        self::checkHostService($factory, FormFactoryInterface::class);
        $twig = self::hostTwig();

        foreach (PreviewForms::formBlocks() as $recipe => $spec) {
            $form = $factory->create($spec['formType'], null, ['csrf_protection' => false]);
            $form->addError(new FormError('Root CSRF failure.'));
            foreach ($form->all() as $child) {
                $child->addError(new FormError('Field invalid.'));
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
        self::checkHostService($factory, FormFactoryInterface::class);
        $twig = self::hostTwig();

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
        $twig = self::hostTwig();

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
        $secret = FixtureValues::value('ux_live_once_only_secret_987654');
        $html = self::hostTwig()->createTemplate(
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
        $twig = self::hostTwig();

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
        $html = self::hostTwig()->createTemplate('<twig:PricingTable :plans="plans" />')->render([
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
        $twig = self::hostTwig();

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

    public function testResourceIndexSkipsContentSlotEvaluationWhenEmpty(): void
    {
        $twig = self::hostTwig();
        $html = $twig->createTemplate(
            '<twig:ResourceIndex title="Projects" :empty="true" emptyTitle="No projects">'
            .'<twig:block name="content">{{ items[0].name }}</twig:block>'
            .'</twig:ResourceIndex>'
        )->render(['items' => []]);

        self::assertStringContainsString('No projects', $html);
    }
}
