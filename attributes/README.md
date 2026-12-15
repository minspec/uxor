# Attributes

Shared Twig filters (`uxor_safe_attributes` and `uxor_safe_url`) enforcing UXor's HTML attribute and URL policy across all Twig component recipes.

## Installation

::: installation

[Find this recipe in the latest published catalog](https://minspec.github.io/uxor/?recipe=attributes#recipes). To install `attributes` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

For an existing installation, compare your `src/UXor/Attributes/SafeAttributesExtension.php` with
`attributes/src/UXor/Attributes/SafeAttributesExtension.php` at the kit revision you chose. Merge the changes
manually to preserve local edits. The two Twig filters keep the same names and arguments.

## Usage

Component recipes install this recipe automatically as a dependency. It copies `src/UXor/Attributes/SafeAttributesExtension.php` (namespace `App\UXor\Attributes`), which Symfony's default `services.yaml` auto-registers as a Twig extension with no manual configuration.

### `uxor_safe_attributes`

Filters a `ComponentAttributes` bag or plain attribute array before rendering:

```twig
{%- set attributes = attributes|uxor_safe_attributes -%}
```

- Drops any attribute whose normalized name (ignoring leading ASCII whitespace/control bytes and case) starts with `on` (inline event handlers) or equals `srcset` or `ping`.
- Keeps the original keys of retained array entries, including integer keys.
- Optionally accepts a list of additional exact attribute keys or `prefix*` patterns to drop. You can pass
  `omitted|keys` in Twig even when the array includes integer keys.

```twig
{%- set attributes = attributes|uxor_safe_attributes(['as', 'href', 'target', 'data-turbo', 'data-turbo-*']) -%}
```

- Runs string `href` and `formaction` attribute values through the `link` URL policy (replacing unsafe schemes with `#`) and string `src` values through the `http` URL policy (dropping unsafe schemes as `null`). Boolean and `null` values stay unchanged.

### `uxor_safe_url`

Validates a URL prop the way browsers parse schemes (stripping ASCII tabs and newlines and trimming leading control/space bytes):

```twig
{%- set _href = href|uxor_safe_url -%}
{%- set _src = src|uxor_safe_url('http', null) -%}
{%- set _action = action|uxor_safe_url('same_origin', null) -%}
```

- `'link'` (default): allows relative URLs plus `http:`, `https:`, `mailto:`, and `tel:`; falls back to `'#'`.
- `'http'`: allows relative URLs plus `http:` and `https:`; pass a second argument (such as `null` or `'#'`) to choose the fallback.
- `'same_origin'`: allows relative same-origin URLs only (such as Symfony's `path('...')` routes); rejects any scheme (including external `http:`/`https:`, HTTP downgrades, and port changes), scheme-relative `//…` references, and backslash network paths (`\\…`, `/\…`, `\/…`, `\…`). Use this policy with a `null` fallback for CSRF-bearing POST form actions and omit the `<form>` and hidden token inputs when it returns `null`.
- A `null` input returns `null`; an empty or whitespace-only string returns the fallback (`'#'` by default, or `null` when passed `null`).

Props and attribute names remain trusted input from application code; these filters provide defense-in-depth for forwarded attributes and link/image props.
