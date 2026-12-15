# Skeleton

Use the skeleton component to indicate a loading status with placeholder elements that look very similar to the type of content that is being loaded such as paragraphs, heading, images, videos, and more.

```twig {"preview":true}
<div class="w-full max-w-sm mx-auto">
    <div role="status">
        <twig:Skeleton class="h-2.5 w-48 mb-4" />
        <div class="space-y-2.5">
            <twig:Skeleton class="h-2 max-w-[360px]" />
            <twig:Skeleton class="h-2 w-[200px]" />
            <twig:Skeleton class="h-2 max-w-[330px]" />
            <twig:Skeleton class="h-2 max-w-[300px]" />
            <twig:Skeleton class="h-2 max-w-[360px]" />
        </div>
        <span class="sr-only">Loading...</span>
    </div>
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://minspec.github.io/uxor/?recipe=skeleton#recipes). To install `skeleton` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

```twig
<twig:Skeleton class="h-[20px] w-[100px]" />
```

Under `prefers-reduced-motion`, the placeholder stays static. Pair placeholders with a single `role="status"` message so screen readers announce the pending region once.

## Examples

### Card placeholder

Use this example to show a placeholder when loading content inside a card.

For this example, install the [card](../card/README.md) recipe and run `composer require symfony/ux-icons:^3.9`.

```twig {"preview":true}
<twig:Card role="status">
    <twig:Card:Header>
        <twig:Skeleton class="flex items-center justify-center h-48 max-w-sm" shape="rounded">
            <twig:ux:icon name="lucide:image" class="w-11 h-11 text-fg-disabled" aria-hidden="true" />
        </twig:Skeleton>
    </twig:Card:Header>

    <twig:Card:Content>
        <twig:Skeleton class="h-2.5 w-48 mb-4" />

        <div class="space-y-2.5">
            <twig:Skeleton class="h-2" />
            <twig:Skeleton class="h-2" />
            <twig:Skeleton class="h-2" />
        </div>

        <div class="flex items-center mt-4">
            <twig:ux:icon name="lucide:circle-user" class="w-8 h-8 text-fg-disabled me-3" aria-hidden="true" />
            <div>
                <twig:Skeleton class="h-2.5 w-32 mb-2" />
                <twig:Skeleton class="w-48 h-2" />
            </div>
        </div>
        <span class="sr-only">Loading...</span>
    </twig:Card:Content>
</twig:Card>
```

### Cold load versus warm refresh

Use a geometry-matched `Skeleton` only for an initial load that has no content yet (for example inside a deferred or lazy Live Component `placeholder`, or a lazy Turbo Frame). Once content is on screen, keep the committed value readable during a warm refresh and show a quiet local status instead of replacing the card with a placeholder.

For this example, install the [card](../card/README.md) recipe.

```twig {"preview":true}
<div class="grid w-full max-w-2xl gap-4 sm:grid-cols-2">
    <twig:Card>
        <twig:Card:Content class="space-y-3">
            <div class="flex items-baseline justify-between gap-2">
                <p class="text-sm font-medium text-body">Revenue</p>
                <span class="text-xs text-body" role="status">Loading…</span>
            </div>
            <div class="space-y-3" aria-busy="true">
                <twig:Skeleton class="h-9 w-32" shape="rounded" />
                <twig:Skeleton class="h-4 w-40" />
            </div>
        </twig:Card:Content>
    </twig:Card>

    <twig:Card>
        <twig:Card:Content class="space-y-3">
            <div class="flex items-baseline justify-between gap-2">
                <p class="text-sm font-medium text-body">Revenue</p>
                <span class="text-xs text-body" role="status">Updating…</span>
            </div>
            <div class="space-y-3" aria-busy="true">
                <p class="text-3xl font-bold tracking-tight text-heading">$48,250</p>
                <p class="text-sm text-body"><span class="font-medium text-fg-success-strong">+12%</span> vs last month</p>
            </div>
        </twig:Card:Content>
    </twig:Card>
</div>
```

## API Reference

::: api-reference
