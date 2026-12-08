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

Render inside `layouts/auth.html.twig` after registration or when an unverified user visits a protected route. Both resending and signing out submit native POST forms with CSRF tokens.

```twig
{% extends 'layouts/auth.html.twig' %}

{% block title %}Verify your email{% endblock %}
{% block content %}
    <twig:VerifyEmail
        :email="app.user.email"
        :feedback="app.flashes('verify_email_info')|first"
        :resendAction="path('app_verify_email_resend')"
        :resendToken="csrf_token('verify-email-resend')"
        :resendDisabled="resendCooldownActive"
        resendDisabledReason="Wait 60 seconds before requesting another email."
        :logoutAction="logout_path()"
        :logoutToken="csrf_token('logout')"
    />
{% endblock %}
```

`changeEmailHref` keeps relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`. `resendAction` and `logoutAction` accept relative or `http(s)` URLs only; omitting a valid action or token omits the form.

## API Reference

::: api-reference
