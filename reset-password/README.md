# Reset Password

A password reset card rendering a Symfony form through the form theme, with an expired-token state and a link back to sign in.

```twig {"preview":true}
<div class="w-full max-w-md">
    <twig:ResetPasswordForm :form="form" loginHref="#" />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=reset-password#recipes). To install `reset-password` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Pairs with [`forgot-password`](../forgot-password/README.md) inside `layouts/auth.html.twig`. `ResetPasswordForm` applies `form/uxor_layout.html.twig` directly to `form`. Pass `feedback` as a controller variable rather than reading `app.flashes` (since `layouts/base.html.twig` already drains `app.flashes` into toasts).

```twig
{% extends 'layouts/auth.html.twig' %}

{% block title %}Reset password{% endblock %}
{% block content %}
    <twig:ResetPasswordForm
        :form="form"
        :invalidToken="tokenInvalid"
        :requestAgainHref="path('app_forgot_password')"
        :loginHref="path('app_login')"
    />
{% endblock %}
```

Return HTTP `422 Unprocessable Entity` from your controller when a submitted form is invalid so Turbo Drive renders validation errors inline. `requestAgainHref` and `loginHref` keep relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`.

## Examples

### Expired reset link

Set `:invalidToken="true"` with `requestAgainHref` when the token cannot be validated or has expired (omitting `form` also triggers the invalid-token state).

```twig {"preview":true}
<div class="w-full max-w-md">
    <twig:ResetPasswordForm
        :invalidToken="true"
        requestAgainHref="#"
        loginHref="#"
    />
</div>
```

## API Reference

::: api-reference
