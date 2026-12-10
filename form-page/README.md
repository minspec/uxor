# Form Page

A create or edit screen wrapping a Symfony form in a card with breadcrumbs, page header, feedback alert, Save/Cancel footer, and an optional danger slot.

```twig {"preview":true}
<div class="w-full">
    <twig:FormPage
        :form="form"
        title="Edit project"
        description="Update workspace metadata and visibility settings."
        sectionTitle="General"
        sectionDescription="These settings appear across the workspace navigation."
        cancelHref="#"
        :breadcrumbs="[{label: 'Home', href: '#'}, {label: 'Projects', href: '#'}, {label: 'Edit'}]"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=form-page#recipes). To install `form-page` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

`FormPage` renders its own `PageHeader` (`h1`), so leave a layout's `page_title` block empty when extending `layouts/app.html.twig`. It applies `form/uxor_layout.html.twig` directly to `form`, so it works even if `twig.form_themes` is not configured globally. By default it renders every field and root form errors once via `form_widget(form)`; override the `fields` block when you want a multi-column grid or grouped sections (`FormPage` emits `form_errors(form)` automatically above custom `fields`, so do not call `form_errors(form)` inside `fields`). Pass `feedback` as a controller variable rather than reading `app.flashes` (since `layouts/base.html.twig` already drains `app.flashes` into toasts).

```twig
{% extends 'layouts/app.html.twig' %}

{% block title %}Edit project{% endblock %}
{% block content %}
    <twig:FormPage
        :form="form"
        title="Edit project"
        :cancelHref="path('app_project_show', {id: project.id})"
        submitLabel="Save project"
    >
        <twig:block name="danger">
            <twig:DangerZone
                actionTitle="Delete project"
                actionLabel="Delete project"
                :action="path('app_project_delete', {id: project.id})"
                :token="csrf_token('delete-project-' ~ project.id)"
            />
        </twig:block>
    </twig:FormPage>
{% endblock %}
```

Return HTTP `422 Unprocessable Entity` from your controller when a submitted form is invalid so Symfony UX Turbo renders the validation errors inline.

`cancelHref` and breadcrumb `href` values keep relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`.

## API Reference

::: api-reference
