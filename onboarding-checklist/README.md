# Onboarding Checklist

A workspace setup card with an automatic completion `Progress` bar, ordered step items, guarded action links, and an optional CSRF-protected dismiss form.

```twig {"preview":true}
<div class="w-full max-w-2xl">
    <twig:OnboardingChecklist
        dismissAction="#"
        dismissToken="preview-only"
        :steps="[
            {title: 'Create your first workspace', description: 'Configure organization name and default region.', completed: true},
            {title: 'Connect a sign-in provider', description: 'Allow teammates to sign in with GitHub or Google.', completed: true},
            {title: 'Invite your team', description: 'Add collaborators and assign workspace roles.', href: '#', actionLabel: 'Invite team'},
            {title: 'Create an API token', description: 'Generate a scoped key for CI deployments.', href: '#', actionLabel: 'Generate key'}
        ]"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=onboarding-checklist#recipes). To install `onboarding-checklist` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Render at the top of a dashboard home page until the user completes or dismisses setup. Completion percentage and badge counts are derived automatically from `steps` entries with `completed: true`.

```twig
<twig:OnboardingChecklist
    :steps="onboardingSteps"
    :dismissAction="path('app_onboarding_dismiss')"
    :dismissToken="csrf_token('onboarding-dismiss')"
/>
```

Each step's `href` keeps relative, `http(s)`, `mailto`, or `tel` URLs; any other scheme renders `#`. `dismissAction` accepts relative or `http(s)` URLs only and requires `dismissToken`.

## API Reference

::: api-reference
