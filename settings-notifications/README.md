# Settings Notifications

A grouped notification-preferences card with accessible `Toggle` switches, CSRF-protected POST saving, and explicit read-only feedback.

```twig {"preview":true}
<div class="w-full max-w-xl">
    <twig:SettingsNotifications
        action="#"
        token="preview-only"
        :groups="[
            {
                title: 'Email updates',
                description: 'Messages sent to your primary account email.',
                items: [
                    {name: 'email_mentions', label: 'Mentions and comments', description: 'When someone mentions you on a project or order.', checked: true},
                    {name: 'email_deployments', label: 'Deployment alerts', description: 'Immediate notice when a production release fails.', checked: true},
                    {name: 'email_digest', label: 'Weekly summary', description: 'A Monday morning overview of team activity.', checked: false}
                ]
            },
            {
                title: 'Security',
                items: [
                    {name: 'security_signins', label: 'New device sign-ins', description: 'Alert when your account signs in from an unfamiliar browser.', checked: true}
                ]
            }
        ]"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=settings-notifications#recipes). To install `settings-notifications` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Drops into `layouts/settings.html.twig` alongside [`settings-profile`](../settings-profile/README.md) and [`settings-password`](../settings-password/README.md). Each enabled switch renders a hidden `value="0"` fallback ahead of its checkbox (disabled switches emit neither), so your controller can distinguish an unchecked enabled toggle (`'0'`) from a locked disabled preference (omitted from the POST payload). Pass `feedback` as a controller variable rather than reading `app.flashes` (since `layouts/base.html.twig` already drains `app.flashes` into toasts).

```twig
{% extends 'layouts/settings.html.twig' %}

{% block title %}Notifications{% endblock %}
{% block page_title %}Settings{% endblock %}
{% block settings_content %}
    <twig:SettingsNotifications
        :action="path('app_settings_notifications')"
        :token="csrf_token('settings-notifications')"
        :feedback="feedback"
        :groups="notificationGroups"
    />
{% endblock %}
```

`action` accepts relative same-origin paths only (such as `path(...)`; external, scheme-relative, and backslash URLs are rejected). Rejecting or omitting `action` or `token`, or passing `:readOnly="true"`, omits the form and hidden token and disables all toggles and the save button with `readOnlyReason` linked via `aria-describedby`. When `groups` is empty, no form or submit button renders.

## API Reference

::: api-reference
