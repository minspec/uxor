# Turbo

Turbo cache helpers, scoped pending status, opt-in change cues, and promoted-frame-safe ephemeral elements, provided as two JavaScript modules (`uxor-turbo.js`, `uxor-pending.js`) and two Stimulus controllers (`uxor-change-cue`, `uxor-ephemeral`).

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=turbo#recipes). To install `turbo` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

The recipes that reset their state before Turbo caches a page, clean up a cached copy as it connects, or use the
recipe's pending/ephemeral helpers install it with them: `popover` (so `date-picker`), `dropdown`, `dialog`, `modal`,
`drawer`, `command-palette`, `confirm-dialog`, `toast`, `data-table`, `data-table-live`, `markdown-editor`, `dropzone`,
`copy-button`, `password-input`, `settings-api-tokens` and `layouts` (`uxor-form-reset`). Install it yourself only for
a controller of your own.
The recipe copies `assets/lib/uxor-turbo.js`, a module with no dependency that a Stimulus controller imports by its
relative path:

```js
import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isKeptOnCache } from '../lib/uxor-turbo.js';

export default class extends Controller {
    connect() {
        // a copy of the page Turbo cached while the panel was open: shown closed
        if (isCachedCopy(this, 'data-panel-opened')) {
            this.close();
        }
    }

    // data-action="turbo:before-cache@document->panel#closeBeforeCache"
    closeBeforeCache() {
        // the page stays on screen, or Turbo moves the panel into the next page: leave it as the user sees it
        if (!isKeptOnCache(this.element)) {
            this.close();
        }
    }

    open() {
        this.element.setAttribute('data-panel-opened', '');
        // …
    }

    close() {
        this.element.removeAttribute('data-panel-opened');
        // …
    }
}
```

It exports:

- `isPromotedFrameCache()`: whether the current `turbo:before-cache` comes from a frame visit promoted to history
  (`data-turbo-action="advance"`, a data table's pages). Turbo then keeps the page on screen and caches the copy it
  took when the frame visit started, so a reset now only changes what the user sees: skip it, and reset what Back
  must not show when the copy connects. False without Turbo.
- `isPermanent(element)`: whether the element is inside an identified `[id][data-turbo-permanent]` element, or is one.
  Turbo moves a matching permanent element into the next page as it is; controllers handling secrets should still clean
  up on full Drive `turbo:before-cache` and treat `isCachedCopy()` as authoritative, because a permanent `id` absent
  from the destination page is cached and restored as a clone. It reads through `Element.prototype.closest`, so a form
  with a field named `closest` works too.
- `isKeptOnCache(element)`: either of the two, the usual reason for a controller to skip its reset on
  `turbo:before-cache`.
- `isCachedCopy(controller, mark)`: whether the controller's element is part of a copy of the page Turbo cached: on
  this controller's first connect, the element already carries `mark`, an attribute a controller sets while the state
  the copy must not show is on screen. A copy holds clones, which keep attributes and get new controllers; the same
  element connecting again (moved in the DOM, a morph, a permanent element kept by a visit) keeps its controller, so a
  later call answers false. Call it once in each `connect()`.

A controller listens to `turbo:before-cache` with a Stimulus action on the document, or adds and removes its own
listener in `connect()` and `disconnect()`; the module adds no listener.

### Scoped pending status (`uxor-pending.js`)

The recipe also copies `assets/lib/uxor-pending.js`, used by `data-table`, `data-table-live` and `markdown-editor`:

- `setPendingStatus(statusElement, pending)`: toggles `data-uxor-pending` directly on that component's own
  `.uxor-pending-status` element (never on an ancestor, so a busy outer frame never reveals an idle nested component's
  label) and mirrors the revealed text into a single persistent polite `role="status"` live region mounted directly on
  `document.body` outside every `aria-busy="true"` subtree once `--uxor-loading-delay` elapses.
- `clearPendingTarget(controller)`: clears the pending status on a Stimulus controller's `pending` target when present.
- `bindLivePending(component, controller, shouldActivate)`: connects a Live Component's `request:started`,
  `loading.state:started`, `loading.state:finished` and `response:error` hooks to `setPendingStatus()`, clearing the
  pending label and polite announcement on settlement, rejected fetches (aborted connections) and HTTP 5xx error
  responses across Symfony UX Live Component `^3.5`.

### Opt-in change cue (`uxor-change-cue`)

The recipe also ships `assets/controllers/uxor_change_cue_controller.js` for briefly emphasizing one meaningful record
change (such as an order badge moving from Pending to Paid) without flashing routine refreshes of unchanged data,
delayed older updates, offscreen rows, cached Back/Forward copies or reduced-motion views.

Both a stable `key` and a non-empty `revision` are required so duplicate deliveries can always be suppressed. For a
Live Component that re-renders in place, mount the controller with `key` and `revision`:

```twig
<twig:Badge
    :variant="order.status == 'paid' ? 'success' : 'warning'"
    data-controller="uxor-change-cue"
    data-uxor-change-cue-key-value="dashboard-home-order-{{ order.key }}"
    data-uxor-change-cue-revision-value="{{ order.revision }}"
>{{ order.status|capitalize }}</twig:Badge>
```

Initial render records the revision silently; when a later update delivers a newer revision, the badge receives a brief
theme-colored backing (`--uxor-change-cue-hold`, default `400ms`, then fades over `--uxor-motion-duration-normal`) while
keeping its text and semantic color readable from the first frame. For a Turbo Stream replacing just the changed row or
badge, also pass `data-uxor-change-cue-highlight-value="true"` alongside `key` and `revision` so the newly inserted
element shows the cue once and ignores duplicate stream deliveries. Without both `key` and `revision`, `highlight`
stays quiet.

### Ephemeral one-time elements (`uxor-ephemeral`)

The recipe also ships `assets/controllers/uxor_ephemeral_controller.js` as a promoted-frame-safe replacement for
`data-turbo-temporary` (which Turbo 8 removes from the live page during a promoted frame visit while caching the
earlier clone intact):

```twig
<div data-controller="uxor-ephemeral" role="status">
    Copy your one-time secret now.
</div>
```

On normal Turbo Drive visits (`!isPromotedFrameCache()`), `uxor-ephemeral` removes the element on `turbo:before-cache`
before Turbo clones the page — even inside a `data-turbo-permanent` ancestor whose `id` may be missing or absent from
the destination. On promoted Turbo Frame visits (`data-turbo-action="advance"`), it leaves the live element on
screen and removes any cached copy unconditionally as soon as Back restores it. On full-document navigations, it also
removes the element on `pagehide` and persisted `pageshow` (`event.persisted`) so browsers that bfcache
`Cache-Control: no-store` responses do not restore one-time content on Back. For responses containing secrets, pair it
with `<meta name="turbo-cache-control" content="no-cache">` and `Cache-Control: no-store`.
