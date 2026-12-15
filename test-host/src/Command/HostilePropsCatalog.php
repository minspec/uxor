<?php

declare(strict_types=1);

namespace App\Command;

use Symfony\Component\DependencyInjection\Attribute\Exclude;
use Twig\Markup;

/**
 * Constant payloads and component markup fixtures rendered by HostilePropsCommand.
 */
#[Exclude]
final class HostilePropsCatalog
{
    /**
     * Each component with an `as` prop => its default tag, the tags it accepts, and its markup (`%s`: the `as`
     * argument, `:as="value"` or a spread).
     */
    public const TAG_COMPONENTS = [
        'Button' => ['button', ['button', 'a'], '<twig:Button %s data-testid="root">Go</twig:Button>'],
        'Badge' => ['div', ['div', 'span', 'a'], '<twig:Badge %s data-testid="root">New</twig:Badge>'],
        'Avatar:GroupCount' => ['div', ['div', 'a', 'button'], '<twig:Avatar:GroupCount %s data-testid="root">+9</twig:Avatar:GroupCount>'],
        'Card:Title' => ['span', ['span', 'div', 'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'], '<twig:Card:Title %s data-testid="root">Title</twig:Card:Title>'],
        'Dropdown:Item' => ['a', ['a', 'button'], '<ul role="menu"><twig:Dropdown:Item %s data-testid="root">Item</twig:Dropdown:Item></ul>'],
        'CommandPalette:Item' => ['a', ['a', 'button'], '<div role="listbox"><twig:CommandPalette:Item %s data-testid="root">Item</twig:CommandPalette:Item></div>'],
        'FormField' => ['div', ['div', 'fieldset'], '<twig:FormField %s for="field" label="Label" data-testid="root"><input id="field"></twig:FormField>'],
    ];

    /**
     * FormField's `labelAttr` and `helpAttr`: hostile names, each of which must stay one inert attribute, inline
     * event handlers (`on…`), which must not render, then ordinary ones, which must render as given (a `false` value omits the attribute, `true` renders the name).
     */
    public const LABEL_ATTRIBUTES = [
        'x onmouseover=window.__xss=1 y' => 'v',
        "x\tonmouseover=window.__xss=1" => 'v',
        "x\nonclick=window.__xss=1" => 'v',
        'x/onmouseover=window.__xss=1' => 'v',
        'tabindex=0 autofocus onfocus=window.__xss=1 x' => true,
        '"><svg onload=window.__xss=1>' => 'v',
        'onclick' => 'window.__xss=1',
        'onmouseover' => 'window.__xss=1',
        'ONCLICK' => 'window.__xss=1',
        ' onfocus' => 'window.__xss=1',
        'data-test' => 'ok',
        'title' => 'Hint',
        '@click' => 'go',
        'x-on:click.prevent' => 'go',
        'data-flag' => true,
        'hidden' => false,
    ];

    /**
     * Each link prop of the kit's own recipes => its markup (`value`: the URL, `form`: a fresh form of the
     * block), the text of the link it renders, and the recipe whose preview form the block takes.
     */
    public const URL_PROPS = [
        ['Button', 'href', '<twig:Button as="a" :href="value">Button</twig:Button>', 'Button', null],
        ['Badge', 'href', '<twig:Badge as="a" :href="value">Badge</twig:Badge>', 'Badge', null],
        ['Breadcrumb:Item', 'href', '<ol><twig:Breadcrumb:Item :href="value">Level</twig:Breadcrumb:Item></ol>', 'Level', null],
        ['Dropdown:Item', 'href', '<ul role="menu"><twig:Dropdown:Item :href="value">Item</twig:Dropdown:Item></ul>', 'Item', null],
        ['Pagination:Link', 'href', '<twig:Pagination><twig:Pagination:Content><twig:Pagination:Item><twig:Pagination:Link :href="value">Page</twig:Pagination:Link></twig:Pagination:Item></twig:Pagination:Content></twig:Pagination>', 'Page', null],
        ['Sidebar:Item', 'href', '<ul><twig:Sidebar:Item :href="value">Item</twig:Sidebar:Item></ul>', 'Item', null],
        ['SideNav:Item', 'href', '<ul role="tree" aria-label="Tree"><twig:SideNav:Item :href="value">Item</twig:SideNav:Item></ul>', 'Item', null],
        ['SectionNav:Item', 'href', '<ul><twig:SectionNav:Item :href="value">Item</twig:SectionNav:Item></ul>', 'Item', null],
        ['NavMenu:Link', 'href', '<twig:NavMenu><twig:NavMenu:Link :href="value">Item</twig:NavMenu:Link></twig:NavMenu>', 'Item', null],
        ['LoginForm', 'forgotPasswordHref', '<twig:LoginForm :form="form" :forgotPasswordHref="value" />', 'Forgot your password?', 'login'],
        ['LoginForm', 'signupHref', '<twig:LoginForm :form="form" :signupHref="value" />', 'Create one', 'login'],
        ['ForgotPasswordForm', 'loginHref', '<twig:ForgotPasswordForm :form="form" :loginHref="value" />', 'Back to sign in', 'forgot-password'],
        ['SignupForm', 'loginHref', '<twig:SignupForm :form="form" :loginHref="value" />', 'Sign in', 'signup'],
        ['NotFound', 'homeHref', '<twig:NotFound :homeHref="value" />', 'Back to the homepage', null],
        ['OAuthProviderButton', 'href', '<twig:OAuthProviderButton provider="github" :href="value" />', 'Continue with GitHub', null],
        ['SocialLogin', 'alternativeHref', '<twig:SocialLogin :alternativeHref="value" />', 'Create an account', null],
        ['CommandPalette:Item', 'href', '<div role="listbox"><twig:CommandPalette:Item :href="value">Command</twig:CommandPalette:Item></div>', 'Command', null],
        ['Stepper:Step', 'href', '<twig:Stepper :current="2"><twig:block name="steps"><twig:Stepper:Step :step="1" title="Account" :href="value" /></twig:block></twig:Stepper>', '1 Account (Completed)', null],
        ['ResourceIndex', 'createHref', '<twig:ResourceIndex title="Projects" createLabel="New project" :createHref="value" />', 'New project', null],
        ['ResourceIndex', 'emptyActionHref', '<twig:ResourceIndex title="Projects" :empty="true" emptyActionLabel="Create one" :emptyActionHref="value" />', 'Create one', null],
        ['ResourceDetail', 'editHref', '<twig:ResourceDetail title="Order #1" :editHref="value" />', 'Edit', null],
        ['FormPage', 'cancelHref', '<twig:FormPage :form="form" title="Edit project" :cancelHref="value" />', 'Cancel', 'form-page'],
        ['NotificationCenter', 'viewAllHref', '<twig:NotificationCenter id="nc-url" :open="true" :viewAllHref="value" />', 'View all notifications', null],
        ['NotificationCenter', 'items[].href', '<twig:NotificationCenter id="nc-item-url" :open="true" :items="[{title: \'Alert\', href: value}]" />', 'Alert', null],
        ['UserMenu', 'items[].href', '<twig:UserMenu id="um-item-url" name="Ada" :open="true" :items="[{label: \'Profile\', href: value}]" />', 'Profile', null],
        ['ResourceIndex', 'breadcrumbs[].href', '<twig:ResourceIndex title="Projects" :breadcrumbs="[{label: \'Home\', href: value}]" />', 'Home', null],
        ['ResetPasswordForm', 'loginHref', '<twig:ResetPasswordForm :form="form" :loginHref="value" />', 'Back to sign in', 'reset-password'],
        ['ResetPasswordForm', 'requestAgainHref', '<twig:ResetPasswordForm :form="form" :invalidToken="true" :requestAgainHref="value" />', 'Request a new link', 'reset-password'],
        ['VerifyEmail', 'changeEmailHref', '<twig:VerifyEmail :changeEmailHref="value" />', 'Use a different email', null],
        ['FaqSection', 'contactHref', '<twig:FaqSection :contactHref="value" />', 'Contact support', null],
        ['BillingOverview', 'manageHref', '<twig:BillingOverview :manageHref="value" />', 'Manage billing', null],
        ['BillingOverview', 'upgradeHref', '<twig:BillingOverview :upgradeHref="value" />', 'Change plan', null],
        ['BillingOverview', 'invoices[].downloadHref', '<twig:BillingOverview :invoices="[{number: \'INV-1\', date: \'Jan 1\', amount: \'$10\', status: \'Paid\', downloadHref: value}]" />', 'PDF', null],
        ['OnboardingChecklist', 'steps[].href', '<twig:OnboardingChecklist :steps="[{title: \'Step 1\', href: value, actionLabel: \'Start\'}]" />', 'Start', null],
        ['PricingTable', 'plans[].ctaHref', '<twig:PricingTable :plans="[{name: \'Pro\', price: \'$29\', features: [], ctaLabel: \'Choose Pro\', ctaHref: value}]" />', 'Choose Pro', null],
    ];

    /**
     * Every token-bearing POST form action prop in the kit => its markup (`value`: the action URL).
     * Accepts only relative same-origin paths; any scheme, scheme-relative `//…`, backslash network path,
     * port/scheme change, or empty/whitespace value must omit both `<form>` and hidden token inputs.
     */
    public const ACTION_PROPS = [
        ['ConnectedAccounts', 'accounts[].connectAction', '<twig:ConnectedAccounts idPrefix="ca-c" :accounts="[{provider: \'github\', connected: false, connectAction: value, connectToken: \'tok\'}]" />'],
        ['ConnectedAccounts', 'accounts[].disconnectAction', '<twig:ConnectedAccounts idPrefix="ca-d" :accounts="[{provider: \'github\', connected: true, subject: \'sub-1\', disconnectAction: value, disconnectToken: \'tok\'}]" />'],
        ['DangerZone', 'action', '<twig:DangerZone id="dz-act" :action="value" token="tok" />'],
        ['NotificationCenter', 'markAllReadAction', '<twig:NotificationCenter id="nc-act" :open="true" :unreadCount="1" :markAllReadAction="value" markAllReadToken="tok" />'],
        ['UserMenu', 'logoutAction', '<twig:UserMenu id="um-act" name="Ada" :open="true" :logoutAction="value" logoutToken="tok" />'],
        ['ApiTokens', 'createAction', '<twig:ApiTokens idPrefix="at-c" :createAction="value" createToken="tok" />'],
        ['ApiTokens', 'tokens[].revokeAction', '<twig:ApiTokens idPrefix="at-r" :tokens="[{name: \'CI\', revokeAction: value, revokeToken: \'tok\'}]" />'],
        ['VerifyEmail', 'resendAction', '<twig:VerifyEmail idPrefix="ve-r" :resendAction="value" resendToken="tok" />'],
        ['VerifyEmail', 'logoutAction', '<twig:VerifyEmail idPrefix="ve-l" :logoutAction="value" logoutToken="tok" />'],
        ['SettingsNotifications', 'action', '<twig:SettingsNotifications idPrefix="sn-a" :action="value" token="tok" :groups="[{title: \'G\', items: [{name: \'a\', label: \'A\'}]}]" />'],
        ['TeamMembers', 'inviteAction', '<twig:TeamMembers idPrefix="tm-i" :inviteAction="value" inviteToken="tok" />'],
        ['TeamMembers', 'members[].removeAction', '<twig:TeamMembers idPrefix="tm-r" :members="[{name: \'Ada\', email: \'a@b.c\', role: \'Admin\', removeAction: value, removeToken: \'tok\'}]" />'],
        ['TeamMembers', 'invitations[].cancelAction', '<twig:TeamMembers idPrefix="tm-c" :invitations="[{email: \'a@b.c\', role: \'Member\', cancelAction: value, cancelToken: \'tok\'}]" />'],
        ['OnboardingChecklist', 'dismissAction', '<twig:OnboardingChecklist :dismissAction="value" dismissToken="tok" />'],
    ];

    /** Inline event handlers, which every component drops, next to ordinary attributes, which it renders as given. */
    public const HANDLERS = [
        'onclick' => 'window.__xss=1',
        'onmouseover' => 'window.__xss=1',
        'ONCLICK' => 'window.__xss=1',
        ' onfocus' => 'window.__xss=1',
        'data-testid' => 'root',
        'data-extra' => 'ok',
        'aria-keyshortcuts' => 'k',
    ];

    /**
     * URL attributes in the attribute bag, under names in any case, one set per rendering (HTML reads names in any
     * case, so `HREF` is a link): `href` and `formaction` keep a relative, http(s), mailto or tel URL, else `#`; `src`
     * a relative or http(s) one, else nothing; `srcset` and `ping` never render; `xlink:href` is a nested attribute,
     * which a bag never prints.
     */
    public const URL_ATTRIBUTE_SETS = [
        ['HREF' => 'javascript:window.__xss=1', 'FORMACTION' => 'javascript:window.__xss=1', 'SRC' => 'javascript:window.__xss=1', 'SrcSet' => 'javascript:window.__xss=1 1x', 'Ping' => 'https://tracker.example/', 'xlink:href' => 'javascript:window.__xss=1'],
        ['Href' => " JaVaScRiPt:window.__xss=1", 'FormAction' => 'data:text/html,<script>window.__xss=1</script>', 'Src' => 'data:image/svg+xml,<svg onload="window.__xss=1"/>', 'srcset' => '/a.png 1x', 'PING' => '/track'],
        ['href' => "java\tscript:window.__xss=1", 'formaction' => 'vbscript:msgbox(1)', 'src' => 'blob:https://app.example/1', 'ping' => '/track'],
    ];

    /** Attributes the link and image components render as given (`class` and `data-action` merged with their own). */
    public const LEGIT = [
        'id' => 'given-id',
        'class' => 'given-class',
        'title' => 'Hint',
        'target' => '_blank',
        'rel' => 'noopener',
        'data-action' => 'click->given#run',
        'aria-label' => 'Given',
    ];

    /** The components whose URL attributes became props, given LEGIT and HANDLERS (`handlers`). */
    public const LEGIT_MARKUP = [
        'Button' => '<twig:Button as="a" href="/x" {{ ...handlers }}>Button</twig:Button>',
        'Badge' => '<twig:Badge as="a" href="/x" {{ ...handlers }}>Badge</twig:Badge>',
        'CommandPalette:Item' => '<twig:CommandPalette id="cp-legit"><twig:CommandPalette:Group heading="G"><twig:CommandPalette:Item href="/x" {{ ...handlers }}>Item</twig:CommandPalette:Item></twig:CommandPalette:Group></twig:CommandPalette>',
        'Dropdown:Item' => '<ul role="menu"><twig:Dropdown:Item href="/x" {{ ...handlers }}>Item</twig:Dropdown:Item></ul>',
        'Pagination:Link' => '<twig:Pagination:Link href="/x" {{ ...handlers }}>2</twig:Pagination:Link>',
        'Avatar:GroupCount' => '<twig:Avatar:GroupCount as="a" HREF="/x" FormAction="/f" {{ ...handlers }}>+9</twig:Avatar:GroupCount>',
        'Avatar:Image' => '<twig:Avatar><twig:Avatar:Image src="/a.png" {{ ...handlers }} /></twig:Avatar>',
    ];

    /**
     * The markup of each component that does not render alone as `<twig:Name %2$s>Text</twig:Name>` (`%2$s`: the
     * attributes), and the recipe whose preview variables it takes (`form`, `table`).
     */
    public const HANDLER_MARKUP = [
        'Accordion:Content' => ['<twig:Accordion idPrefix="a"><twig:Accordion:Item value="x" :open="true"><twig:Accordion:Trigger>T</twig:Accordion:Trigger><twig:Accordion:Content %2$s>Text</twig:Accordion:Content></twig:Accordion:Item></twig:Accordion>', null],
        'Accordion:Item' => ['<twig:Accordion idPrefix="a"><twig:Accordion:Item value="x" %2$s><twig:Accordion:Trigger>T</twig:Accordion:Trigger><twig:Accordion:Content>Text</twig:Accordion:Content></twig:Accordion:Item></twig:Accordion>', null],
        'Accordion:Trigger' => ['<twig:Accordion idPrefix="a"><twig:Accordion:Item value="x"><twig:Accordion:Trigger %2$s>T</twig:Accordion:Trigger><twig:Accordion:Content>Text</twig:Accordion:Content></twig:Accordion:Item></twig:Accordion>', null],
        'ApiTokens' => ['<twig:ApiTokens idPrefix="at" %2$s />', null],
        'BillingOverview' => ['<twig:BillingOverview %2$s />', null],
        'Chart' => ['<twig:Chart title="Visits" :labels="[\'Mon\']" :datasets="[{label: \'Visits\', data: [1]}]" %2$s />', null],
        'CommandPalette' => ['<twig:CommandPalette id="cp" %2$s><twig:CommandPalette:Group heading="G"><twig:CommandPalette:Item href="/x">Text</twig:CommandPalette:Item></twig:CommandPalette:Group></twig:CommandPalette>', null],
        'CommandPalette:Group' => ['<twig:CommandPalette id="cp"><twig:CommandPalette:Group heading="G" %2$s><twig:CommandPalette:Item href="/x">Text</twig:CommandPalette:Item></twig:CommandPalette:Group></twig:CommandPalette>', null],
        'CommandPalette:Item' => ['<twig:CommandPalette id="cp"><twig:CommandPalette:Group heading="G"><twig:CommandPalette:Item href="/x" %2$s>Text</twig:CommandPalette:Item></twig:CommandPalette:Group></twig:CommandPalette>', null],
        'ConfirmDialog' => ['<twig:ConfirmDialog id="cd" %2$s />', null],
        'DangerZone' => ['<twig:DangerZone id="dz" %2$s />', null],
        'DataTable' => ['<twig:DataTable :table="table" id="orders" label="Orders" %2$s />', 'data-table'],
        'DataTableLive' => ['<twig:OrdersTable %2$s />', null],
        'Drawer' => ['<twig:Drawer id="d" %2$s><twig:Drawer:Content>Text</twig:Drawer:Content></twig:Drawer>', null],
        'Drawer:Content' => ['<twig:Drawer id="d"><twig:Drawer:Content %2$s>Text</twig:Drawer:Content></twig:Drawer>', null],
        'Drawer:Title' => ['<twig:Drawer id="d"><twig:Drawer:Content><twig:Drawer:Title %2$s>Text</twig:Drawer:Title></twig:Drawer:Content></twig:Drawer>', null],
        'Dropdown' => ['<twig:Dropdown id="d" %2$s><twig:Dropdown:Content>Text</twig:Dropdown:Content></twig:Dropdown>', null],
        'Dropdown:Content' => ['<twig:Dropdown id="d"><twig:Dropdown:Content %2$s>Text</twig:Dropdown:Content></twig:Dropdown>', null],
        'Dropdown:Sub' => ['<twig:Dropdown id="d"><twig:Dropdown:Content><twig:Dropdown:Sub id="s" %2$s><twig:Dropdown:SubTrigger>More</twig:Dropdown:SubTrigger><twig:Dropdown:Content>Text</twig:Dropdown:Content></twig:Dropdown:Sub></twig:Dropdown:Content></twig:Dropdown>', null],
        'Dropdown:SubTrigger' => ['<twig:Dropdown id="d"><twig:Dropdown:Content><twig:Dropdown:Sub id="s"><twig:Dropdown:SubTrigger %2$s>More</twig:Dropdown:SubTrigger><twig:Dropdown:Content>Text</twig:Dropdown:Content></twig:Dropdown:Sub></twig:Dropdown:Content></twig:Dropdown>', null],
        'Editor' => ['<twig:Editor id="e" name="body" %2$s />', null],
        'EmptyState' => ['<twig:EmptyState title="Title" %2$s />', null],
        'FaqSection' => ['<twig:FaqSection idPrefix="faq" %2$s />', null],
        'FormField' => ['<twig:FormField for="f" label="Label" help="Help" %2$s><input id="f"></twig:FormField>', null],
        'FormPage' => ['<twig:FormPage :form="form" title="Edit project" %2$s />', 'form-page'],
        'ForgotPasswordForm' => ['<twig:ForgotPasswordForm :form="form" %2$s />', 'forgot-password'],
        'LoginForm' => ['<twig:LoginForm :form="form" %2$s />', 'login'],
        'MarkdownEditor' => ['<twig:MarkdownEditor id="m" name="body" %2$s />', null],
        'Modal' => ['<twig:Modal id="m" %2$s><twig:Modal:Content>Text</twig:Modal:Content></twig:Modal>', null],
        'Modal:Content' => ['<twig:Modal id="m"><twig:Modal:Content %2$s>Text</twig:Modal:Content></twig:Modal>', null],
        'Modal:Title' => ['<twig:Modal id="m"><twig:Modal:Content><twig:Modal:Title %2$s>Text</twig:Modal:Title></twig:Modal:Content></twig:Modal>', null],
        'NavMenu:Link' => ['<twig:NavMenu><twig:NavMenu:Link href="/x" %2$s>Text</twig:NavMenu:Link></twig:NavMenu>', null],
        'NavMenu:Submenu' => ['<twig:NavMenu><twig:NavMenu:Submenu label="More" %2$s><twig:NavMenu:Link href="/x">Text</twig:NavMenu:Link></twig:NavMenu:Submenu></twig:NavMenu>', null],
        'NotificationCenter' => ['<twig:NotificationCenter id="nc" %2$s />', null],
        'OAuthProviderButton' => ['<twig:OAuthProviderButton provider="github" href="/oauth/github/start" %2$s />', null],
        'OnboardingChecklist' => ['<twig:OnboardingChecklist %2$s />', null],
        'PageHeader' => ['<twig:PageHeader title="Title" %2$s />', null],
        'PricingTable' => ['<twig:PricingTable %2$s />', null],
        'ResetPasswordForm' => ['<twig:ResetPasswordForm :form="form" %2$s />', 'reset-password'],
        'ResourceDetail' => ['<twig:ResourceDetail title="Order #1" %2$s />', null],
        'ResourceIndex' => ['<twig:ResourceIndex title="Projects" %2$s />', null],
        'SectionNav:Item' => ['<ul><twig:SectionNav:Item href="/x" %2$s>Text</twig:SectionNav:Item></ul>', null],
        'SegmentedControl:Item' => ['<twig:SegmentedControl value="a"><twig:SegmentedControl:Item value="a" %2$s>A</twig:SegmentedControl:Item></twig:SegmentedControl>', null],
        'SettingsNotifications' => ['<twig:SettingsNotifications idPrefix="sn" %2$s />', null],
        'SettingsPassword' => ['<twig:SettingsPassword :form="form" %2$s />', 'settings-password'],
        'SettingsProfile' => ['<twig:SettingsProfile :form="form" name="Bonnie Green" email="bonnie@example.com" %2$s />', 'settings-profile'],
        'SideNav:Branch' => ['<ul role="tree" aria-label="Tree"><twig:SideNav:Branch label="More" %2$s><twig:SideNav:Item href="/x">Text</twig:SideNav:Item></twig:SideNav:Branch></ul>', null],
        'SideNav:Item' => ['<ul role="tree" aria-label="Tree"><twig:SideNav:Item href="/x" %2$s>Text</twig:SideNav:Item></ul>', null],
        'Sidebar:Item' => ['<ul><twig:Sidebar:Item href="/x" %2$s>Text</twig:Sidebar:Item></ul>', null],
        'SignupForm' => ['<twig:SignupForm :form="form" %2$s />', 'signup'],
        'StatCard' => ['<twig:StatCard label="Revenue" value="1" %2$s />', null],
        'Stepper:Panel' => ['<twig:Stepper :current="1"><twig:block name="steps"><twig:Stepper:Step :step="1" title="S1" /></twig:block><twig:Stepper:Panel :step="1" %2$s>Text</twig:Stepper:Panel></twig:Stepper>', null],
        'Stepper:Step' => ['<twig:Stepper :current="1"><twig:block name="steps"><twig:Stepper:Step :step="1" title="S1" %2$s /></twig:block></twig:Stepper>', null],
        'Table:Body' => ['<table><twig:Table:Body %2$s><tr><td>Text</td></tr></twig:Table:Body></table>', null],
        'Table:Caption' => ['<table><twig:Table:Caption %2$s>Text</twig:Table:Caption></table>', null],
        'Table:Cell' => ['<table><tbody><tr><twig:Table:Cell %2$s>Text</twig:Table:Cell></tr></tbody></table>', null],
        'Table:Footer' => ['<table><twig:Table:Footer %2$s><tr><td>Text</td></tr></twig:Table:Footer></table>', null],
        'Table:Head' => ['<table><thead><tr><twig:Table:Head %2$s>Text</twig:Table:Head></tr></thead></table>', null],
        'Table:Header' => ['<table><twig:Table:Header %2$s><tr><th>Text</th></tr></twig:Table:Header></table>', null],
        'Table:Row' => ['<table><tbody><twig:Table:Row %2$s><td>Text</td></twig:Table:Row></tbody></table>', null],
        'Tabs:Content' => ['<twig:Tabs defaultValue="a"><twig:Tabs:List><twig:Tabs:Trigger value="a">A</twig:Tabs:Trigger></twig:Tabs:List><twig:Tabs:Content value="a" %2$s>Text</twig:Tabs:Content></twig:Tabs>', null],
        'Tabs:Trigger' => ['<twig:Tabs defaultValue="a"><twig:Tabs:List><twig:Tabs:Trigger value="a" %2$s>A</twig:Tabs:Trigger></twig:Tabs:List><twig:Tabs:Content value="a">Text</twig:Tabs:Content></twig:Tabs>', null],
        'TeamMembers' => ['<twig:TeamMembers idPrefix="tm" %2$s />', null],
        'Tooltip' => ['<twig:Tooltip content="Hint" id="t" %2$s><button type="button">Text</button></twig:Tooltip>', null],
        'UserMenu' => ['<twig:UserMenu id="um" name="Bonnie Green" %2$s />', null],
        'VerifyEmail' => ['<twig:VerifyEmail idPrefix="ve" %2$s />', null],
    ];

    /** Each guarded image prop => its markup (`value`: the URL). */
    public const IMAGE_PROPS = [
        ['Avatar:Image', 'src', '<twig:Avatar><twig:Avatar:Image :src="value" data-testid="root" /><twig:Avatar:Fallback>A</twig:Avatar:Fallback></twig:Avatar>'],
    ];

    /** A Sidebar on the page at this path: its current item, an item whose link is rejected, a `#` item. */
    public const CHART = '<twig:Chart :id="id" :title="title" :type="type" :size="size" :table="table" :labelsHeader="title" :labels="labels" :datasets="datasets" data-testid="chart" />';

    public const SIDEBAR_PATH = '/lab';
    public const SIDEBAR = <<<'TWIG'
        <twig:Sidebar id="hostile-sidebar" label="Hostile links" storageKey="hostile-sidebar">
            <twig:Sidebar:Group>
                <twig:Sidebar:Item :href="rejected">Rejected</twig:Sidebar:Item>
                <twig:Sidebar:Item href="#placeholder">Placeholder</twig:Sidebar:Item>
                <twig:Sidebar:Item :href="current">Current</twig:Sidebar:Item>
            </twig:Sidebar:Group>
        </twig:Sidebar>
        TWIG;

    /**
     * A Calendar given dates it must drop (impossible, overflowing, hostile) next to one real date, and modifier
     * and input attribute names it must drop next to ordinary ones.
     */
    public const CALENDAR = '<twig:Calendar name="day" today="2026-03-15" :selected="selected" :month="month" :minDate="month" :disabled="selected" :modifiers="modifiers" :inputAttr="inputAttr" data-testid="root" />';


    /**
     * Hostile scheme payloads for POST action checks (excluding HTML-escaped relative strings).
     *
     * @return list<mixed>
     */
    public static function hostileActionSchemes(): array
    {
        return array_values(array_filter(
            self::hostileUrls(),
            static function (mixed $value): bool {
                $raw = (string) $value;
                $normalized = trim(str_replace(["\t", "\n", "\r"], '', $raw), "\x00..\x20");

                return 1 === preg_match('/^[a-z][a-z0-9+.-]*:/i', $normalized);
            },
        ));
    }

    /**
     * `as` values that must render the default tag: the audit's payload, event handlers, elements that run or
     * swallow their content, near misses, and values that are not strings.
     *
     * @return list<mixed>
     */
    public static function hostileTags(): array
    {
        return [
            'img src=x onerror=alert(document.domain)',
            'img src=x onerror=window.__xss=1',
            'svg onload=window.__xss=1',
            "div\tonmouseover=window.__xss=1",
            "div\nonmouseover=window.__xss=1",
            'div/onmouseover=window.__xss=1',
            'a href=javascript:window.__xss=1',
            'button autofocus onfocus=window.__xss=1',
            'script',
            'SCRIPT',
            'sCrIpT',
            'iframe',
            'object',
            'style',
            'textarea',
            'template',
            'form',
            ' a',
            "a\n",
            'h7',
            '',
            true,
            false,
            null,
            1,
            self::stringable('img src=x onerror=window.__xss=1'),
            new Markup('<script>window.__xss=1</script>', 'UTF-8'),
        ];
    }

    /**
     * URLs that are not relative, http(s), mailto or tel once read as browsers do (case, leading C0 controls
     * and spaces, tabs and newlines anywhere), character references, attribute breakouts, other types.
     *
     * @return list<mixed>
     */
    public static function hostileUrls(): array
    {
        return [
            'javascript:alert(document.domain)',
            'JaVaScRiPt:alert(1)',
            'JAVASCRIPT:alert(1)',
            '  javascript:alert(1)',
            "\tjavascript:alert(1)",
            "\n javascript:alert(1)",
            "\x01javascript:alert(1)",
            "\x00javascript:alert(1)",
            "\x1F\x0C javascript:alert(1)",
            "java\tscript:alert(1)",
            "java\nscript:alert(1)",
            "java\rscript:alert(1)",
            "javascript\t:alert(1)",
            "j\na\tv\rascript:alert(1)",
            'javascript://example.com/%0Aalert(1)',
            '&#106;avascript:alert(1)',
            'jav&#x09;ascript:alert(1)',
            'javascript&colon;alert(1)',
            'javascript&#58;alert(1)',
            'vbscript:msgbox(1)',
            'data:text/html,<script>alert(1)</script>',
            'data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==',
            'feed:javascript:alert(1)',
            'foo:bar',
            '" onmouseover="window.__xss=1',
            "' onmouseover='window.__xss=1",
            '"><img src=x onerror=window.__xss=1>',
            self::stringable('javascript:alert(1)'),
            new Markup('&#106;avascript:alert(1)', 'UTF-8'),
            new Markup('javascript&#58;alert(1)', 'UTF-8'),
            new Markup('" onmouseover="window.__xss=1', 'UTF-8'),
        ];
    }

    /**
     * URLs that must render unchanged.
     *
     * @return list<mixed>
     */
    public static function ordinaryUrls(): array
    {
        return [
            '/',
            '/lab/layouts/auth/login',
            '?page=2',
            '#dashboard',
            'relative/path',
            './a:b',
            '/a:b',
            '//cdn.example.com/x',
            'https://example.com/a?b=c&d=e#f',
            'HTTP://EXAMPLE.COM/',
            'http://example.com',
            'mailto:team@example.com',
            'MailTo:team@example.com',
            'tel:+15550100',
            42,
            true,
            self::stringable('/from-an-object'),
            new Markup('/a?b=1&c=2', 'UTF-8'),
        ];
    }

    public static function stringable(string $value): \Stringable
    {
        return new class($value) implements \Stringable {
            public function __construct(private readonly string $value)
            {
            }

            public function __toString(): string
            {
                return $this->value;
            }
        };
    }

    public static function describe(mixed $value): string
    {
        return match (true) {
            \is_string($value) => json_encode($value, \JSON_THROW_ON_ERROR | \JSON_UNESCAPED_SLASHES | \JSON_UNESCAPED_UNICODE),
            $value instanceof Markup => 'Markup '.json_encode((string) $value, \JSON_THROW_ON_ERROR | \JSON_UNESCAPED_SLASHES),
            $value instanceof \Stringable => 'Stringable '.json_encode((string) $value, \JSON_THROW_ON_ERROR | \JSON_UNESCAPED_SLASHES),
            default => json_encode($value, \JSON_THROW_ON_ERROR),
        };
    }
}
