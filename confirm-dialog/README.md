# Confirm Dialog

An accessible native `<dialog>` confirmation prompt with smooth transitions and optional `Turbo.config.forms.confirm` integration to replace `window.confirm()`.

```twig {"preview":true}
<twig:ConfirmDialog
    id="confirm-delete-preview"
    title="Delete project?"
    description="This permanently removes the project and its webhook history. This action cannot be undone."
    confirmLabel="Delete project"
    variant="danger"
>
    <twig:block name="trigger">
        <twig:Button type="button" variant="danger" {{ ...confirm_trigger_attrs }}>Delete project</twig:Button>
    </twig:block>
</twig:ConfirmDialog>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=confirm-dialog#recipes). To install `confirm-dialog` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

### With a CSRF-protected POST form

```twig
<twig:ConfirmDialog
    id="revoke-token-{{ token.id }}"
    title="Revoke API token?"
    description="Requests using this token will fail immediately."
>
    <twig:block name="trigger">
        <twig:Button type="button" variant="outline-danger" size="sm" {{ ...confirm_trigger_attrs }}>Revoke</twig:Button>
    </twig:block>
    <twig:block name="confirm">
        <form method="post" action="{{ path('app_token_revoke', {id: token.id}) }}">
            <input type="hidden" name="_token" value="{{ csrf_token('revoke_token_' ~ token.id) }}">
            <twig:Button type="submit" variant="danger" size="sm">Revoke token</twig:Button>
        </form>
    </twig:block>
</twig:ConfirmDialog>
```

### Replacing `window.confirm()` for `data-turbo-confirm`

Mount one `<twig:ConfirmDialog id="app-confirm" :turbo="true" />` in your base layout. Any Symfony form carrying `data-turbo-confirm="Archive these items?"` opens the styled dialog instead of the browser's native alert box, focusing the Cancel button first and restoring the configured `description` when reopened manually.

### Events

When using the default confirm button or invoking `uxor-confirm-dialog#confirm` / `uxor-confirm-dialog#cancel`, the `uxor-confirm-dialog` controller dispatches Stimulus custom events on its root element before closing:

- `uxor-confirm-dialog:confirm`: dispatched once when the active prompt is confirmed.
- `uxor-confirm-dialog:cancel`: dispatched once when the active prompt is cancelled via the cancel button, `Escape`, or clicking outside the dialog.

Listen to them with a Stimulus action (for example `data-action="uxor-confirm-dialog:confirm->item#delete"`).

## Examples

### Brand confirmation

```twig {"preview":true}
<twig:ConfirmDialog
    id="confirm-publish-preview"
    title="Publish release notes?"
    description="All workspace subscribers will receive an email digest for this release."
    confirmLabel="Publish now"
    variant="brand"
>
    <twig:block name="trigger">
        <twig:Button type="button" variant="brand" {{ ...confirm_trigger_attrs }}>Publish release</twig:Button>
    </twig:block>
</twig:ConfirmDialog>
```

Dialog entrance and exit transitions use the shared `dialog` recipe (`assets/lib/uxor-dialog.js`), installed automatically with `confirm-dialog`.

## API Reference

::: api-reference
