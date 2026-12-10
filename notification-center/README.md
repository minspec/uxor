# Notification Center

An application shell notifications bell with an unread indicator, anchored popover feed, CSRF-protected mark-all-read action, and automatic empty state.

```twig {"preview":true}
<div class="flex min-h-88 w-full items-start justify-end pt-2">
    <twig:NotificationCenter
        id="preview-notifications"
        :open="true"
        markAllReadAction="#"
        markAllReadToken="preview-only"
        viewAllHref="#"
        :items="[
            {title: 'Deployment succeeded', description: 'Atlas API v2.4 is live in eu-west-1.', time: '2 minutes ago', href: '#', unread: true},
            {title: 'New comment on #1042', description: 'Bonnie Green mentioned you in Order #1042.', time: '18 minutes ago', href: '#', unread: true},
            {title: 'Weekly digest ready', description: 'Your team summary for March is available.', time: 'Yesterday'}
        ]"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=notification-center#recipes). To install `notification-center` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Place `NotificationCenter` in your `Navbar` actions slot alongside `UserMenu`. When `unreadCount` is omitted or non-numeric, unread items are counted from `items` entries with `unread: true`, and each unread row pairs its visual dot with screen-reader `(Unread)` text.

```twig
<twig:NotificationCenter
    id="app-notifications"
    :items="notifications"
    :markAllReadAction="path('app_notifications_read_all')"
    :markAllReadToken="csrf_token('notifications-read-all')"
    :viewAllHref="path('app_notifications_index')"
/>
```

`viewAllHref` and `items[].href` keep relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`. `markAllReadAction` accepts relative same-origin paths only (such as `path(...)`); rejecting or omitting `markAllReadAction` or `markAllReadToken` omits both the form and hidden token.

## Examples

### Empty feed

When `items` is empty, the popover displays `EmptyState` inside the feed container.

```twig {"preview":true}
<div class="flex min-h-72 w-full items-start justify-end pt-2">
    <twig:NotificationCenter
        id="preview-notifications-empty"
        :open="true"
        :items="[]"
    />
</div>
```

## API Reference

::: api-reference
