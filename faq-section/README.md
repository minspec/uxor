# FAQ Section

An expandable frequently asked questions section built on `Accordion`, with an optional contact support prompt.

```twig {"preview":true}
<div class="w-full max-w-3xl">
    <twig:FaqSection
        description="Answers to common questions about billing, security, and team workspaces."
        contactHref="#"
        :items="[
            {question: 'Can I change my plan later?', answer: 'Yes. Upgrades apply immediately with prorated billing, and downgrades take effect at the start of the next billing cycle.', open: true},
            {question: 'How does seat billing work?', answer: 'You are only billed for active workspace members. Pending invitations and deactivated accounts do not consume seats.'},
            {question: 'Where is our workspace data stored?', answer: 'All customer records are encrypted in transit and at rest in your selected EU or US region.'}
        ]"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=faq-section#recipes). To install `faq-section` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Pass `items` as `{question, answer, open?}` entries. Set `:multiple="true"` to allow several answers to remain expanded at once, or `variant="flush"` for a borderless divider style. `contactHref` keeps relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`.

```twig
<twig:FaqSection
    title="Billing FAQ"
    :contactHref="path('app_support')"
    :items="faqItems"
/>
```

## API Reference

::: api-reference
