# Stepper

A multi-step progress indicator supporting horizontal and vertical layouts, completed/current/upcoming/error states, linkable Turbo Drive routes, and interactive client-side panels.

```twig {"preview":true}
<twig:Stepper :current="2" class="max-w-2xl">
    <twig:block name="steps">
        <twig:Stepper:Step :step="1" title="Account" description="Basic profile details" />
        <twig:Stepper:Step :step="2" title="Workspace" description="Organization & billing" />
        <twig:Stepper:Step :step="3" title="Review" description="Confirm and launch" />
    </twig:block>
    <twig:Stepper:Panel :step="1">
        <p class="font-medium text-heading">Step 1: Account details</p>
        <p class="mt-1">Choose your display name and sign-in email.</p>
    </twig:Stepper:Panel>
    <twig:Stepper:Panel :step="2">
        <p class="font-medium text-heading">Step 2: Workspace setup</p>
        <p class="mt-1">Pick a workspace slug, default currency, and plan tier.</p>
    </twig:Stepper:Panel>
    <twig:Stepper:Panel :step="3">
        <p class="font-medium text-heading">Step 3: Review and launch</p>
        <p class="mt-1">Verify your settings before creating the workspace.</p>
    </twig:Stepper:Panel>
    <div class="flex items-center justify-between gap-2">
        <twig:Button type="button" variant="outline" size="sm" data-action="click->uxor-stepper#previous">Previous</twig:Button>
        <twig:Button type="button" size="sm" data-action="click->uxor-stepper#next">Next step</twig:Button>
    </div>
</twig:Stepper>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=stepper#recipes). To install `stepper` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

### Multi-page Symfony wizard

Pass `href` on completed steps to navigate server-rendered steps with Turbo Drive while omitting `Stepper:Panel`. Horizontal steppers automatically distribute columns to fit the number of steps, `linear` mode disables upcoming interactive step buttons, and `status="error"` pairs the danger styling with an alert icon and screen-reader status text:

```twig
<twig:Stepper :current="2" orientation="vertical">
    <twig:block name="steps">
        <twig:Stepper:Step :step="1" title="Account" href="{{ path('app_onboarding_account') }}" />
        <twig:Stepper:Step :step="2" title="Workspace" />
        <twig:Stepper:Step :step="3" title="Invite team" :interactive="false" />
    </twig:block>
</twig:Stepper>
```

### Actions and events

For interactive client-side steppers, `uxor-stepper` exposes three Stimulus actions and dispatches a custom event whenever the active step changes:

- `uxor-stepper#goTo`: jumps to the 1-based step given in `data-uxor-stepper-step-param` (blocked for upcoming steps when `:linear="true"`). Interactive `Stepper:Step` buttons wire this automatically.
- `uxor-stepper#next` / `uxor-stepper#previous`: advance or move back one step within the available range.
- `uxor-stepper:change`: dispatched on the `Stepper` root element after moving to a new step, with `detail: { step }` set to the new 1-based step number. Listen with a Stimulus action such as `data-action="uxor-stepper:change->wizard#syncStep"`.

## Examples

### Vertical with error state

```twig {"preview":true}
<twig:Stepper :current="2" orientation="vertical" class="max-w-sm">
    <twig:block name="steps">
        <twig:Stepper:Step :step="1" title="Connect repository" description="GitHub App authorized" />
        <twig:Stepper:Step :step="2" title="Verify domain" description="DNS TXT record not found" status="error" />
        <twig:Stepper:Step :step="3" title="Deploy" description="Publish production site" />
    </twig:block>
</twig:Stepper>
```

## API Reference

::: api-reference
