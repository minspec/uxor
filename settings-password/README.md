# Settings Password

A password-change settings card rendering a Symfony form through the form theme, built to drop into `layouts/settings.html.twig`.

```twig {"preview":true}
<div class="w-full max-w-xl">
    <twig:SettingsPassword
        :form="form"
        helperNote="Use at least 12 characters. Updating your password signs out other active sessions."
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=settings-password#recipes). To install `settings-password` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Matches [`settings-profile`](../settings-profile/README.md) and [`connected-accounts`](../connected-accounts/README.md) inside `layouts/settings.html.twig`. `SettingsPassword` applies `form/uxor_layout.html.twig` directly to `form`. Return HTTP `422 Unprocessable Entity` from your controller when a submitted form is invalid so Turbo Drive renders validation errors inline, and pass `feedback` as a controller variable rather than reading `app.flashes` (since `layouts/base.html.twig` already drains `app.flashes` into toasts).

```twig
{% extends 'layouts/settings.html.twig' %}

{% block title %}Password{% endblock %}
{% block page_title %}Settings{% endblock %}
{% block settings_content %}
    <twig:SettingsPassword
        :form="form"
        :feedback="feedback"
    />
{% endblock %}
```

## API Reference

::: api-reference
