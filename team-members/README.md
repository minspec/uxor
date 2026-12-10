# Team Members

A workspace membership settings card with an invite form, active member directory, last-owner protection, `ConfirmDialog` removal, and pending invitations.

```twig {"preview":true}
<div class="w-full max-w-2xl">
    <twig:TeamMembers
        inviteAction="#"
        inviteToken="preview-only"
        :members="[
            {name: 'Bonnie Green', email: 'bonnie@example.com', role: 'Owner', roleVariant: 'brand', cannotRemove: true, cannotRemoveReason: 'Assign another owner before leaving this workspace.'},
            {name: 'Jese Leos', email: 'jese@example.com', role: 'Admin', roleVariant: 'gray', removeAction: '#', removeToken: 'preview-only'},
            {name: 'Lana Byrd', email: 'lana@example.com', role: 'Member', roleVariant: 'gray', removeAction: '#', removeToken: 'preview-only'}
        ]"
        :invitations="[
            {email: 'neil@example.com', role: 'Member', sentAt: '2 days ago', cancelAction: '#', cancelToken: 'preview-only'}
        ]"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=team-members#recipes). To install `team-members` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Drops into `layouts/settings.html.twig`. Every mutation (invite, member removal, invitation cancellation) uses a native CSRF-protected POST form whose hidden CSRF field defaults to `tokenName = '_token'` and whose action must be a relative same-origin path (such as `path(...)`). The invite form submits `email` and (when `roles` is non-empty) `role`; active member removal confirms through `ConfirmDialog`, while pending-invitation cancellation submits a direct POST form. Pass `feedback` as a controller variable rather than reading `app.flashes` (since `layouts/base.html.twig` already drains `app.flashes` into toasts).

```twig
<twig:TeamMembers
    :inviteAction="path('app_team_invite')"
    :inviteToken="csrf_token('team-invite')"
    :members="members"
    :invitations="pendingInvitations"
/>
```

When `:readOnly="true"`, `cannotRemove` is set, or a member's `removeAction` or `removeToken` is missing or rejected, active member removal renders a disabled button with no `ConfirmDialog`, form, or hidden token, linked via `aria-describedby` to `readOnlyReason` when `readOnly` is `true`, otherwise `cannotRemoveReason` or a screen-reader note. By contrast, the invite form and each pending invitation's "Cancel invite" form are omitted entirely when `:readOnly="true"` or their action or token is missing or rejected. `cannotRemove` explains your policy in the UI; always enforce last-owner and permission rules on the server too.

## API Reference

::: api-reference
