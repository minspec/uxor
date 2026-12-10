# User Menu

An application shell account menu: avatar trigger, identity header, navigation links, and a CSRF-protected POST sign-out form inside a keyboard-navigable dropdown.

```twig {"preview":true}
<div class="flex min-h-72 w-full items-start justify-end pt-2">
    <twig:UserMenu
        id="preview-user-menu"
        name="Bonnie Green"
        email="bonnie@example.com"
        :open="true"
        :items="[
            {label: 'Profile', href: '#'},
            {label: 'Account settings', href: '#'},
            {label: 'Billing', href: '#'}
        ]"
        logoutAction="#"
        logoutToken="preview-only"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=user-menu#recipes). To install `user-menu` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Place `UserMenu` in your `Navbar` actions slot (for example in `layouts/app.html.twig`). Pass `logoutAction` using your logout route (`path('app_logout')`, not `logout_path()` or `logout_url()` which append `?_csrf_token=...` to the URL) and `logoutToken` so sign-out runs through a native POST request with `data-turbo="false"`, `data-turbo-prefetch="false"`, and Symfony's `csrf-protection` Stimulus controller on the hidden token input (so default Symfony 7.4/8.x stateless `logout` tokens work alongside session-bound tokens).

```twig
<twig:UserMenu
    id="app-user-menu"
    :name="app.user.name"
    :email="app.user.email"
    :items="[
        {label: 'Profile', href: path('app_settings_profile')},
        {label: 'Settings', href: path('app_settings')}
    ]"
    :logoutAction="path('app_logout')"
    :logoutToken="csrf_token('logout')"
/>
```

Add custom grouped items (including items with icons) through the default `content` block using `<twig:Dropdown:Group>` and `<twig:Dropdown:Item>`.

`items[].href` keeps relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`. `logoutAction` accepts relative same-origin paths only (such as `path('app_logout')`); rejecting or omitting `logoutAction` or `logoutToken` omits both the sign-out form and hidden token.

## API Reference

::: api-reference
