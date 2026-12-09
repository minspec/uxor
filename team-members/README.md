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

Drops into `layouts/settings.html.twig`. Every mutation (invite, member removal, invitation cancellation) uses a native CSRF-protected POST form whose action must be a relative same-origin path (such as `path(...)`). Rejected or missing actions or tokens, `cannotRemove`, or `:readOnly="true"` disable the action without rendering a form or hidden token.

```twig
<twig:TeamMembers
    :inviteAction="path('app_team_invite')"
    :inviteToken="csrf_token('team-invite')"
    :members="members"
    :invitations="pendingInvitations"
/>
```

`cannotRemove` explains your policy in the UI (associated via `aria-describedby`); always enforce last-owner and permission rules on the server too.

## API Reference

::: api-reference
