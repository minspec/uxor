# Resource Index

A collection index screen with breadcrumb, page header, optional KPI strip, filter toolbar, list area, and built-in empty state.

For this example, install the [segmented-control](../segmented-control/README.md), [stat-card](../stat-card/README.md), and [table](../table/README.md) recipes.

```twig {"preview":true}
<div class="w-full">
    <twig:ResourceIndex
        title="Projects"
        description="Manage active client workspaces and deployment pipelines."
        count="24 projects"
        createLabel="New project"
        createHref="#"
        :breadcrumbs="[{label: 'Home', href: '#'}, {label: 'Projects'}]"
    >
        <twig:block name="stats">
            <div class="grid grid-cols-1 gap-4 @2xl:grid-cols-3">
                <twig:StatCard label="Active" value="18" trend="up" change="+3" period="this month" />
                <twig:StatCard label="In review" value="4" />
                <twig:StatCard label="Archived" value="2" />
            </div>
        </twig:block>
        <twig:block name="toolbar">
            <twig:SegmentedControl value="all" label="Filter projects">
                <twig:SegmentedControl:Item value="all">All</twig:SegmentedControl:Item>
                <twig:SegmentedControl:Item value="active">Active</twig:SegmentedControl:Item>
                <twig:SegmentedControl:Item value="archived">Archived</twig:SegmentedControl:Item>
            </twig:SegmentedControl>
        </twig:block>
        <twig:Card>
            <twig:Table>
                <twig:Table:Header>
                    <twig:Table:Row>
                        <twig:Table:Head>Project</twig:Table:Head>
                        <twig:Table:Head>Owner</twig:Table:Head>
                        <twig:Table:Head>Status</twig:Table:Head>
                    </twig:Table:Row>
                </twig:Table:Header>
                <twig:Table:Body>
                    <twig:Table:Row>
                        <twig:Table:Cell class="font-medium text-heading">Atlas API</twig:Table:Cell>
                        <twig:Table:Cell>Bonnie Green</twig:Table:Cell>
                        <twig:Table:Cell><twig:Badge variant="success" size="sm">Active</twig:Badge></twig:Table:Cell>
                    </twig:Table:Row>
                    <twig:Table:Row>
                        <twig:Table:Cell class="font-medium text-heading">Northwind Portal</twig:Table:Cell>
                        <twig:Table:Cell>Jese Leos</twig:Table:Cell>
                        <twig:Table:Cell><twig:Badge variant="warning" size="sm">In review</twig:Badge></twig:Table:Cell>
                    </twig:Table:Row>
                </twig:Table:Body>
            </twig:Table>
        </twig:Card>
    </twig:ResourceIndex>
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=resource-index#recipes). To install `resource-index` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

`ResourceIndex` renders its own `PageHeader` (`h1`), so leave a layout's `page_title` block empty when extending `layouts/app.html.twig`. Pass any `Table`, `DataTable`, `DataTableLive`, or card list as the default `content` block, and flip `empty` to `true` when the query returns no items.

```twig
{% extends 'layouts/app.html.twig' %}

{% block title %}Projects{% endblock %}
{% block content %}
    <twig:ResourceIndex
        title="Projects"
        description="All workspaces in your organization."
        :count="projects|length ~ ' projects'"
        createLabel="New project"
        :createHref="path('app_project_new')"
        :empty="projects is empty"
        emptyTitle="No projects yet"
        emptyDescription="Create your first workspace to invite collaborators."
    >
        <twig:DataTable :table="table" id="projects" label="Projects" />
    </twig:ResourceIndex>
{% endblock %}
```

`createHref`, `emptyActionHref`, and breadcrumb `href` values keep relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`.

## Examples

### Empty collection

Pass `empty="true"` to swap the collection slot for an `EmptyState` card automatically reusing `createLabel` and `createHref` (or overriding them with `emptyActionLabel`, `emptyActionHref`, or the `emptyActions` block).

```twig {"preview":true}
<div class="w-full">
    <twig:ResourceIndex
        title="Webhooks"
        description="Receive real-time HTTP notifications when workspace events occur."
        :empty="true"
        emptyTitle="No webhooks configured"
        emptyDescription="Add an endpoint URL to start delivering signed event payloads."
        createLabel="Add endpoint"
        createHref="#"
    />
</div>
```

## API Reference

::: api-reference
