# Billing Overview

A subscription and billing settings screen combining current plan summary, accessible quota meters (`Progress` with `role="meter"`), portal actions, and an invoice history table.

```twig {"preview":true}
<div class="w-full max-w-3xl">
    <twig:BillingOverview
        planName="Team"
        planStatus="Active"
        planStatusVariant="success"
        planPrice="$49 / month"
        renewalNote="Renews on 1 April 2026 · Visa ending in 4242"
        manageHref="#"
        upgradeHref="#"
        :usage="[
            {label: 'Team seats', used: '8', limit: '10 seats', percent: 80, variant: 'brand'},
            {label: 'Monthly API requests', used: '420k', limit: '500k requests', percent: 84, variant: 'warning'}
        ]"
        :invoices="[
            {number: 'INV-2026-003', date: '1 Mar 2026', amount: '$49.00', status: 'Paid', statusVariant: 'success', downloadHref: '#'},
            {number: 'INV-2026-002', date: '1 Feb 2026', amount: '$49.00', status: 'Paid', statusVariant: 'success', downloadHref: '#'},
            {number: 'INV-2026-001', date: '1 Jan 2026', amount: '$49.00', status: 'Paid', statusVariant: 'success', downloadHref: '#'}
        ]"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=billing-overview#recipes). To install `billing-overview` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Drops into `layouts/settings.html.twig` alongside [`settings-profile`](../settings-profile/README.md) and [`team-members`](../team-members/README.md). `manageHref`, `upgradeHref`, and each invoice's `downloadHref` keep relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`.

```twig
{% extends 'layouts/settings.html.twig' %}

{% block title %}Billing{% endblock %}
{% block page_title %}Settings{% endblock %}
{% block settings_content %}
    <twig:BillingOverview
        :planName="subscription.planName"
        :planStatus="subscription.statusLabel"
        :planPrice="subscription.formattedPrice"
        :renewalNote="subscription.renewalSummary"
        :manageHref="path('app_billing_portal')"
        :upgradeHref="path('app_pricing')"
        :usage="usageMeters"
        :invoices="invoices"
    />
{% endblock %}
```

## API Reference

::: api-reference
