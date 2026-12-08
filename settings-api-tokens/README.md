# Settings API Tokens

An API token management settings card with token generation, a one-time secret reveal box with `CopyButton`, active token table, and `ConfirmDialog` CSRF revocation.

```twig {"preview":true}
<div class="w-full max-w-3xl">
    <twig:ApiTokens
        createdToken="ux_live_example_9f8a7b6c5d4e3f2a1b0c"
        createAction="#"
        createToken="preview-only"
        :tokens="[
            {name: 'CI deploy runner', prefix: 'ux_live_4k9m…', scopes: ['deploy', 'read'], lastUsed: '14 minutes ago', expiresAt: 'Jun 12, 2026', revokeAction: '#', revokeToken: 'preview-only'},
            {name: 'Local staging sync', prefix: 'ux_live_8p2q…', scopes: ['read'], lastUsed: '3 days ago', expiresAt: 'Never', revokeAction: '#', revokeToken: 'preview-only'}
        ]"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=settings-api-tokens#recipes). To install `settings-api-tokens` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Drops into `layouts/settings.html.twig`. Flash the plaintext token once after generation and pass it via `createdToken` (never store plaintext tokens in your database—store only a secure hash and short display prefix).

```twig
{% extends 'layouts/settings.html.twig' %}

{% block title %}API tokens{% endblock %}
{% block page_title %}Settings{% endblock %}
{% block settings_content %}
    <twig:ApiTokens
        :createdToken="app.flashes('api_token_created')|first"
        :createAction="path('app_api_tokens_create')"
        :createToken="csrf_token('api-tokens-create')"
        :tokens="tokens"
    />
{% endblock %}
```

## Examples

### Empty token list

When `tokens` is empty, `ApiTokens` displays `EmptyState` below the create form.

```twig {"preview":true}
<div class="w-full max-w-2xl">
    <twig:ApiTokens
        idPrefix="api-tokens-empty"
        createAction="#"
        createToken="preview-only"
        :tokens="[]"
    />
</div>
```

## API Reference

::: api-reference
