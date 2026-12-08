# Resource Detail

A resource show screen with breadcrumb, status badge, header actions, structured metadata card, main content area, and an optional responsive sidebar column.

For this example, install the [table](../table/README.md) recipe.

```twig {"preview":true}
<div class="w-full">
    <twig:ResourceDetail
        title="Order #1042"
        description="Placed on 12 March 2026 by Bonnie Green"
        status="Paid"
        statusVariant="success"
        editHref="#"
        :breadcrumbs="[{label: 'Home', href: '#'}, {label: 'Orders', href: '#'}, {label: '#1042'}]"
        :details="[
            {label: 'Customer', value: 'Bonnie Green'},
            {label: 'Email', value: 'bonnie@example.com'},
            {label: 'Payment method', value: 'Visa ending in 4242'},
            {label: 'Total', value: '$249.00'}
        ]"
    >
        <twig:Card>
            <twig:Card:Header>
                <twig:Card:Title as="h2" class="text-base">Line items</twig:Card:Title>
            </twig:Card:Header>
            <twig:Table>
                <twig:Table:Header>
                    <twig:Table:Row>
                        <twig:Table:Head>Item</twig:Table:Head>
                        <twig:Table:Head>Qty</twig:Table:Head>
                        <twig:Table:Head>Amount</twig:Table:Head>
                    </twig:Table:Row>
                </twig:Table:Header>
                <twig:Table:Body>
                    <twig:Table:Row>
                        <twig:Table:Cell class="font-medium text-heading">Team plan (annual)</twig:Table:Cell>
                        <twig:Table:Cell>1</twig:Table:Cell>
                        <twig:Table:Cell>$199.00</twig:Table:Cell>
                    </twig:Table:Row>
                    <twig:Table:Row>
                        <twig:Table:Cell class="font-medium text-heading">Extra seats</twig:Table:Cell>
                        <twig:Table:Cell>2</twig:Table:Cell>
                        <twig:Table:Cell>$50.00</twig:Table:Cell>
                    </twig:Table:Row>
                </twig:Table:Body>
            </twig:Table>
        </twig:Card>
        <twig:block name="aside">
            <twig:Card>
                <twig:Card:Header>
                    <twig:Card:Title as="h2" class="text-base">Activity</twig:Card:Title>
                </twig:Card:Header>
                <twig:Card:Content>
                    <ul class="space-y-3 text-sm">
                        <li>
                            <p class="font-medium text-heading">Payment captured</p>
                            <p class="text-xs text-body">12 March, 14:22</p>
                        </li>
                        <li>
                            <p class="font-medium text-heading">Receipt emailed</p>
                            <p class="text-xs text-body">12 March, 14:23</p>
                        </li>
                    </ul>
                </twig:Card:Content>
            </twig:Card>
        </twig:block>
    </twig:ResourceDetail>
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=resource-detail#recipes). To install `resource-detail` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

`ResourceDetail` renders its own `PageHeader` (`h1`), so leave a layout's `page_title` block empty when extending `layouts/app.html.twig`. It uses a container query (`@4xl:grid-cols-3`) so the sidebar column sits next to the main column only when the block itself has room beside an app sidebar, and collapses cleanly to one column on phones or narrow containers. Omit the `aside` block to give the primary column the full width.

```twig
{% extends 'layouts/app.html.twig' %}

{% block title %}Order #{{ order.number }}{% endblock %}
{% block content %}
    <twig:ResourceDetail
        :title="'Order #' ~ order.number"
        :description="'Placed ' ~ order.createdAt|date('j F Y')"
        :status="order.statusLabel"
        statusVariant="success"
        :editHref="path('app_order_edit', {id: order.id})"
        :details="[
            {label: 'Customer', value: order.customer.name},
            {label: 'Total', value: order.formattedTotal}
        ]"
    >
        <twig:block name="actions">
            <twig:Button variant="outline" as="a" :href="path('app_order_invoice', {id: order.id})">Download invoice</twig:Button>
        </twig:block>

        {# Related tables or Tabs #}
    </twig:ResourceDetail>
{% endblock %}
```

`editHref` and breadcrumb `href` values keep relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`.

## API Reference

::: api-reference
