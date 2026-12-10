# Side nav

A multi-level navigation tree: links grouped in branches that open and close, at any depth, with the keyboard of a tree view; the open branches hold across Turbo visits, and the branch of the current page opens.

```twig {"preview":true}
<div data-turbo="false" class="w-full max-w-xs p-2">
    <p id="overview" tabindex="-1" class="hidden target:block">Overview: this guide covers installation, forms and components.</p>
    <p id="installation" tabindex="-1" class="hidden target:block">Installation: add the toolkit to your application before installing its recipes.</p>
    <p id="fields" tabindex="-1" class="hidden target:block">Fields: give each control a label and a name for form submission.</p>
    <p id="validation" tabindex="-1" class="hidden target:block">Validation: show each field’s error beside its control.</p>
    <p id="components" tabindex="-1" class="hidden target:block">Components: compose a form from labels, inputs and buttons.</p>
    <p id="controllers" tabindex="-1" class="hidden target:block">Controllers: connect a Stimulus controller to add keyboard and pointer interactions.</p>
    <nav aria-label="Documentation">
        <twig:SideNav label="Documentation" storageKey="side-nav-preview">
            <twig:SideNav:Item href="#overview">
                <twig:block name="icon"><twig:ux:icon name="lucide:chart-pie" class="size-5" /></twig:block>
                Overview
            </twig:SideNav:Item>
            <twig:SideNav:Branch label="Guides">
                <twig:block name="icon"><twig:ux:icon name="lucide:file-code" class="size-5" /></twig:block>
                <twig:SideNav:Item href="#installation">Installation</twig:SideNav:Item>
                <twig:SideNav:Branch label="Forms">
                    <twig:SideNav:Item href="#fields" :active="true">Fields</twig:SideNav:Item>
                    <twig:SideNav:Item href="#validation">Validation</twig:SideNav:Item>
                </twig:SideNav:Branch>
            </twig:SideNav:Branch>
            <twig:SideNav:Branch label="Reference">
                <twig:block name="icon"><twig:ux:icon name="lucide:list" class="size-5" /></twig:block>
                <twig:SideNav:Item href="#components">Components</twig:SideNav:Item>
                <twig:SideNav:Item href="#controllers">Controllers</twig:SideNav:Item>
            </twig:SideNav:Branch>
        </twig:SideNav>
    </nav>
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=side-nav#recipes). To install `side-nav` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Use your application’s route names for the `path()` calls and matching `route` attributes.

```twig
<nav aria-label="Main">
    <twig:SideNav label="Main" storageKey="main-nav">
        <twig:SideNav:Item href="{{ path('app_dashboard') }}" route="app_dashboard">
            <twig:block name="icon"><twig:ux:icon name="lucide:chart-pie" class="size-5" /></twig:block>
            Dashboard
        </twig:SideNav:Item>
        <twig:SideNav:Branch label="Orders">
            <twig:block name="icon"><twig:ux:icon name="lucide:shopping-cart" class="size-5" /></twig:block>
            <twig:SideNav:Item href="{{ path('app_orders') }}" route="app_orders">All orders</twig:SideNav:Item>
            <twig:SideNav:Branch label="Returns">
                <twig:SideNav:Item href="{{ path('app_returns_open') }}" route="app_returns_open">Open</twig:SideNav:Item>
            </twig:SideNav:Branch>
        </twig:SideNav:Branch>
    </twig:SideNav>
</nav>
```

- **Structure:** `SideNav` is the tree (`role="tree"`), `SideNav:Item` a link and `SideNav:Branch` a labelled branch
  holding items and branches, nested as deep as needed. The tree is not a landmark: put it in a `<nav>` with a
  name, or in a `Sidebar`, which is one.
- **Names:** a branch is named by its row, the label it shows: its children sit in a `role="group"`, which browsers
  leave out of the branch's name, as the WAI-ARIA tree view examples do. It has no `aria-label`, so its name is
  always its visible text, which a speech-input user can say.
- **Current page:** on every connect, Turbo visits included, the controller marks the item whose link has the current
  URL's path (`aria-current="page"`); a link to a fragment of the page (`#…`) is never marked. `route` also marks it
  on the server, and its branches then render open, so a full page load shows them open from the first paint.
  `:active` forces the state and turns the URL matching off for the whole tree, so do not use it in a
  `data-turbo-permanent` tree: Turbo keeps the first page's tree, and its forced state with it.
- **Open branches:** a branch renders closed, or open with `open` or when it holds the current page. The controller
  saves which branches are open in `sessionStorage`, under `storageKey`, and restores them on every connect: the
  state holds across Turbo visits, Back and Forward, and reloads in the same tab. Then it opens the branches holding
  the current page. Give each tree of the app its own `storageKey`, or `:storageKey="null"` to save nothing. The
  same tree rendered twice, in the `Sidebar` and in a `MobileNav`, takes the same key: a tree hidden then shown again
  restores the state saved meanwhile, so the two agree. A
  branch is saved under its place in the tree, from the labels of its branches: give `name` to a branch whose label
  changes (a count, a translation).
- **Keyboard:** the tree is one Tab stop, on the current page's item when it is shown. Up and Down move between the
  shown items; Right opens a branch, then moves into it; Left closes a branch, then moves to its parent; Home and End
  go to the first and last item; typing letters moves to the next item starting with them. Enter or Space follows a
  link, or opens or closes a branch. A click on a branch's row opens or closes it, and so does assistive technology's
  click on the branch (a TalkBack double-tap, a speech command); a click beside its children does nothing.
- **Turbo:** the tree works on every page or inside a `data-turbo-permanent` element; such an element needs an `id`.
- **Motion:** a branch's chevron turns with a transform transition (`--uxor-motion-duration-normal`) and its branch list fades in (`opacity`, `--uxor-motion-duration-fast`); both stop under `prefers-reduced-motion`.

### In a sidebar

For this example, install the [sidebar](../sidebar/README.md) recipe.

```twig
<twig:Sidebar id="sidebar" data-turbo-permanent>
    <twig:block name="header">…brand…</twig:block>
    <twig:SideNav label="Main" storageKey="main-nav">
        …
    </twig:SideNav>
</twig:Sidebar>
```

The sidebar's `<nav>` names the tree's landmark. Collapsed to its icons, the sidebar shows the top level's icons only:
give each top-level item and branch an icon. On small screens, the `Navbar` menu button opens the sidebar over the
page, tree included; or render the same tree, with the same `storageKey`, in a
[`MobileNav`](../mobile-nav/README.md), a modal drawer, as the `layouts` app layout does.

Marking the current item is the `navigation` recipe's module (`assets/lib/uxor-navigation.js`), which
`ux:install side-nav` installs with it.

## API Reference

::: api-reference
