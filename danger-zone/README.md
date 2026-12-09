# Danger Zone

A destructive-action card pairing a danger-bordered warning, a native `<dialog>` confirmation prompt, a CSRF-protected POST form, and explicit disabled-state explanations.

```twig {"preview":true}
<div class="w-full max-w-xl">
    <twig:DangerZone
        id="delete-project"
        actionTitle="Delete project"
        actionDescription="Permanently delete Atlas API, its environments, and all deployment history."
        actionLabel="Delete project"
        confirmTitle="Delete Atlas API?"
        confirmDescription="All environments, secrets, and logs for Atlas API will be permanently erased."
        confirmLabel="Delete project"
        action="#"
        token="preview-only"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=danger-zone#recipes). To install `danger-zone` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Supply a server-generated `action` route and a CSRF `token` (submitted in the `tokenName` hidden field, which defaults to `'_token'`). Clicking the danger button opens `ConfirmDialog`; its submit button uses `confirmLabel` and submits the native POST form. Setting `method` (such as `DELETE`) emits a hidden `_method` input, which requires Symfony's `framework.http_method_override: true` setting. Use the optional `content` block to add extra destructive-action rows or notes below the primary action.

```twig
<twig:DangerZone
    id="delete-workspace"
    actionTitle="Delete workspace"
    actionDescription="This removes all projects, members, and billing history."
    actionLabel="Delete workspace"
    confirmTitle="Delete workspace?"
    confirmDescription="This action cannot be undone."
    confirmLabel="Delete workspace"
    :action="path('app_workspace_delete', {id: workspace.id})"
    :token="csrf_token('delete-workspace-' ~ workspace.id)"
    method="DELETE"
/>
```

`action` accepts relative same-origin paths only (such as `path(...)`; external, scheme-relative, and backslash URLs are rejected). When `action` is missing or rejected, when `token` is empty, or when `disabled` is `true`, no form or token renders; the button stays disabled and references `disabledReason` through `aria-describedby`.

## Examples

### Unavailable action

Use `:disabled="true"` with `disabledReason` when policy blocks deletion (for example when active subscriptions or other owners must be removed first).

```twig {"preview":true}
<div class="w-full max-w-xl">
    <twig:DangerZone
        id="delete-blocked"
        actionTitle="Delete organization"
        actionDescription="Cancel all plans and remove all repositories before deleting."
        actionLabel="Delete organization"
        :disabled="true"
        disabledReason="Transfer organization ownership or cancel the active subscription first."
    />
</div>
```

## API Reference

::: api-reference
