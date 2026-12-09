# Verify Email

An email verification prompt card with target address, feedback alert, CSRF-protected resend POST form, cooldown disabled state, and sign-out option.

```twig {"preview":true}
<div class="w-full max-w-md">
    <twig:VerifyEmail
        email="bonnie@example.com"
        feedback="We just sent a fresh verification link."
        resendAction="#"
        resendToken="preview-only"
        changeEmailHref="#"
        logoutAction="#"
        logoutToken="preview-only"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=verify-email#recipes). To install `verify-email` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Render inside `layouts/auth.html.twig` after registration or when an unverified user visits a protected route. Both resending and signing out submit native POST forms with CSRF tokens (with different default hidden input names: `resendTokenName = '_token'` vs `logoutTokenName = '_csrf_token'`). The logout form sets `data-turbo="false" data-turbo-prefetch="false"`, and its hidden input carries `data-controller="csrf-protection"` so Symfony 7.4/8.x stateless `logout` tokens work out of the box. Pass `path('app_logout')` rather than `logout_path()` or `logout_url()` (which append `?_csrf_token=...` to the URL), and pass `feedback` as a controller variable rather than reading `app.flashes` (since `layouts/base.html.twig` already drains `app.flashes` into toasts).

```twig
{% extends 'layouts/auth.html.twig' %}

{% block title %}Verify your email{% endblock %}
{% block content %}
    <twig:VerifyEmail
        :email="app.user.email"
        :feedback="feedback"
        :resendAction="path('app_verify_email_resend')"
        :resendToken="csrf_token('verify-email-resend')"
        :resendDisabled="resendCooldownActive"
        resendDisabledReason="Wait 60 seconds before requesting another email."
        :logoutAction="path('app_logout')"
        :logoutToken="csrf_token('logout')"
    />
{% endblock %}
```

`changeEmailHref` keeps relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`. `resendAction` and `logoutAction` accept relative same-origin paths only (such as `path(...)`); rejecting or omitting a valid action or token omits both the form and its hidden token. When resending is unavailable or `:resendDisabled="true"`, the component renders a disabled button referencing `resendDisabledReason` via `aria-describedby`; when logout is unavailable, the sign-out button is omitted.

## API Reference

::: api-reference
