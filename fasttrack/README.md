# Fast Track

Create a local Symfony Docker project with UXor’s Composer development package and a working Mate recipe
catalog. Choose a blank project to add your own routes, or start with an editable four-page website.

## Create a project

Start Docker on your machine. The installer uses Bash, curl, tar, a SHA-256 utility (`sha256sum` or
`shasum`), and Docker with the Compose plugin. The PHP container runs Composer and Symfony commands.
The first build needs internet access to download the image and application dependencies.

Choose a published release whose assets include `install.sh` and `website.tar.gz`. Replace `X.Y.Z` with that
release’s tag in the commands below. Run the installer from the directory where you keep your projects.
Use a new name or an empty directory. [UXor releases](https://github.com/xormania/uxor/releases)

```bash
installer_url=https://github.com/xormania/uxor/releases/download/X.Y.Z/install.sh
set -o pipefail
curl -fsSL "$installer_url" | bash -s -- my-app
```

To start the website alongside the blank project, use a different project name and free ports.

```bash
curl -fsSL "$installer_url" | HTTP_PORT=8081 HTTPS_PORT=8444 bash -s -- my-site --template website
```

Open the printed `URL:` and edit files in the printed `Project:` directory. The default HTTPS URL is
`https://localhost:8443/`. When another project is using the default ports, pass free ports to **Bash**
on the right of the pipe. The default HTTP port is 8080, and HTTP/3 uses the chosen HTTPS port unless you
set `HTTP3_PORT` separately.

Caddy serves HTTPS with a local certificate. If your browser prompts for trust, export the project’s
public root certificate from its directory and import it into the trust store your browser uses.

```bash
docker compose cp php:/data/caddy/pki/authorities/local/root.crt ./caddy-local-root.crt
```

## Make your first edit

In either project, run this from the generated project directory to look up the `kbd` recipe through Mate.

```bash
docker compose exec php vendor/bin/mate tools:call uxor_catalog --query=kbd --format=json
```

**Blank project.** Add `src/Controller/HelloController.php` with the contents below. Visit `/hello` at the
printed URL and look for “Hello from my app.”

```php
<?php

namespace App\Controller;

use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

final class HelloController
{
    #[Route('/hello', name: 'app_hello', methods: ['GET'])]
    public function __invoke(): Response
    {
        return new Response('Hello from my app.');
    }
}
```

**Website.** Open Home, Services, About and Contact through the shared navigation. Change the heading in
`templates/site/home.html.twig` and reload Home. For a change you can see on all four pages, edit
`--color-brand` in `assets/styles/site.css` and look at the active link in the navigation. Edit the
navigation in `templates/site/layout.html.twig` and the routes in `config/routes/site.yaml`.

To stop and restart either project, run these commands in its directory. Reopen the printed HTTPS URL to
see your edits.

```bash
docker compose stop
docker compose start
```

## Recover a partial installation

If Docker reports a port collision, choose free ports for the retry or stop the other project from its own
directory. If a setup command fails after project creation, follow the recovery commands printed by the
installer. Preserve the partial project before reusing its name. You can also rerun the original installation
command with a fresh name and free ports.

## Build and serve a candidate

From the UXor checkout, build the distribution from a full commit SHA or an `X.Y.Z` release tag. The builder
reads the committed revision. Contributors need Git and Python 3 for this step.

```bash
revision=$(git rev-parse HEAD)
dist_dir=$(mktemp -d)
base_url="http://127.0.0.1:8765/$revision"
tools/build-fasttrack --ref "$revision" --base-url "$base_url" --output "$dist_dir/$revision"
printf 'Installer URL: %s/install.sh\n' "$base_url"
python3 -m http.server 8765 --bind 127.0.0.1 --directory "$dist_dir"
```

Leave the server running. In another terminal, use the printed installer URL in the same commands as above.
Serve candidates over loopback HTTP for local verification or HTTPS for a remote host.

The installer records the source commit and the SHA-256 digests of the archives it downloads. It verifies
each download and fetches `website.tar.gz` when you select `--template website`. Both project types start
from the same Symfony Docker revision and install the published `xormania/uxor` development package at
`0.3.6`. The website installs its runtime dependencies in the generated app and its recipes from the
`0.3.6` kit. [Pinned Symfony Docker source](https://github.com/dunglas/symfony-docker/tree/138993880ccc17bc49d8ea74a0d3449c00465128)
· [Website template source](../packages/website/)

## Verify a published release

Once the release is public, use its versioned download URL from a machine with ordinary anonymous HTTPS
access. Replace `X.Y.Z` with the published tag and choose four free ports. These commands create both
projects in a fresh local directory.

```bash
cd "$(mktemp -d)"
installer_url=https://github.com/xormania/uxor/releases/download/X.Y.Z/install.sh
set -o pipefail
curl -fsSL "$installer_url" | HTTP_PORT=8080 HTTPS_PORT=8443 bash -s -- my-app
curl -fsSL "$installer_url" | HTTP_PORT=8081 HTTPS_PORT=8444 bash -s -- my-site --template website
```

1. In each project run the Mate lookup from [Make your first edit](#make-your-first-edit). Confirm the result
   identifies the `kbd` recipe. Record the installer revision and both printed URLs.
2. As the host user, create the blank project's `HelloController.php` from the example. Visit `/hello` at its
   printed URL and confirm the response text matches the controller.
3. Open the website at its printed URL. Follow Home, Services, About and Contact and confirm each page has its
   own heading. Edit the home heading and shared brand color on the host, reload, and confirm the new heading
   on Home and the new active-link color on all four pages.
4. Run `docker compose stop` and then `docker compose start` in each project. Reopen the same URLs and check
   the blank route, edited heading and shared color again.
