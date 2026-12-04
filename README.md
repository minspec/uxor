# UXor

UXor provides Twig components, forms and ready-made pages for Symfony. Symfony UX Toolkit copies the recipes
you choose into your application, where your team can edit them. The Composer development package gives you
and your coding agent a searchable recipe catalog, setup guidance and diagnostics.

## Install

**Start a new project with Docker.** Fast Track creates a local Symfony development app with UXor and Mate.
Run it on a machine you control, in a private workspace. The command runs the script delivered by UXor’s
GitHub release over HTTPS with your account’s Docker access. The download URL becomes available when
release `0.3.7` publishes its installer and website archive.
[UXor releases](https://github.com/xormania/uxor/releases).

```bash
set -o pipefail
curl -fsSL https://github.com/xormania/uxor/releases/download/0.3.7/install.sh | bash -s -- my-app
```

For an editable four-page website, choose `--template website`. This example uses separate ports so it can
run alongside the blank project.

```bash
set -o pipefail
curl -fsSL https://github.com/xormania/uxor/releases/download/0.3.7/install.sh | HTTP_PORT=8081 HTTPS_PORT=8444 bash -s -- my-site --template website
```

**[Set up UXor with the Composer development package](packages/uxor/README.md)** to start in a new or existing
Symfony application. Follow the guide to install `xormania/uxor` and render your first component. Use the guide
for your [published release](https://github.com/xormania/uxor/releases) when installing. A development branch
can describe a package version that is still awaiting publication.

| What do you want to do? | Start here |
| --- | --- |
| See what UXor looks like | [Open the UXor site](https://xormania.github.io/uxor/) for the demo app and the recipe gallery of the latest release. |
| Add a component to a configured app | [Find a recipe in this version](packages/uxor/resources/uxor/docs/docs/RECIPES.md) or [render your first component](packages/uxor/README.md#use). |
| Install the kit directly or configure the tools yourself | [Direct Toolkit installation](INSTALL.md) · [Advanced configuration](packages/uxor/OPERATIONS.md) |
| Work on UXor itself | Open `CONTRIBUTING.md` on your branch. For the default branch, [read the contributor guide on GitHub](https://github.com/xormania/uxor/blob/HEAD/CONTRIBUTING.md). |

## Requirements

The standard Symfony setup uses Twig, Stimulus, AssetMapper and TailwindBundle's standalone compiler.
See the [kit requirements](INSTALL.md#requirements) for supported versions and extensions.

## Documentation

- [Agent onboarding](packages/uxor/resources/uxor/docs/docs/AGENT-ONBOARDING.md) walks through a first task in your application.
- [Composer configuration](packages/uxor/resources/uxor/docs/docs/COMPOSER-CONFIGURATION.md) lists the defaults for this version.
- [Using and updating recipes](packages/uxor/resources/uxor/docs/docs/GUIDE.md) covers application-owned changes.
- [Application testing](packages/uxor/resources/uxor/docs/docs/APPLICATION-TESTING.md) covers verification in your app.

UXor is independently maintained. MIT licensed. See the [license](LICENSE) and [attribution](NOTICE).
