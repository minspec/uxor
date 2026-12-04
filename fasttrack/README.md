# Fast Track

Create a local Symfony Docker project with UXor’s Composer development package and a working Mate recipe
catalog. Choose a blank project to add your own routes, or start with an editable four-page website.

## Create a project

Start Docker on your machine. The installer uses Bash, curl, tar, a SHA-256 utility (`sha256sum` or
`shasum`), and Docker with the Compose plugin. The PHP container runs Composer and Symfony commands.
The first build needs internet access to download the image and application dependencies.

The download URL below becomes available when release `0.3.7` publishes `install.sh` and
`website.tar.gz`. Run either installation command from the directory where you keep your projects.
Use a new name or an empty directory. [UXor releases](https://github.com/xormania/uxor/releases)

Choose a directory in your home on a local filesystem that reports and enforces Unix ownership, mode
bits and access control lists (ACLs). On WSL, use your Linux home directory. Windows-backed and
network mounts can have externally managed permissions or unreadable ACLs beyond the launcher's
checks. The launcher checks the resolved project and temporary paths before setup.
Each directory in those paths must belong to you or root. A shared-writable ancestor needs the sticky
bit, as on `/tmp`. The project directory itself must allow writes only by its owner. Fast Track creates
a new project directory with mode `0700` and preserves the mode of an eligible empty directory.

On Linux, choose a project and temporary workspace without extended or default ACLs. On macOS,
the launcher rejects ACL grants it can read. Use a location where your account can read the ACL
on every directory in both paths. Native macOS
verification is pending. If a permissions check fails, choose a different location or set `TMPDIR`
to a private directory for the Bash command.

**Blank project**

```bash
set -o pipefail
curl -fsSL https://github.com/xormania/uxor/releases/download/0.3.7/install.sh | bash -s -- my-app
```

To start an editable website, use `--template website`. These ports allow it to run alongside the blank app.

```bash
set -o pipefail
curl -fsSL https://github.com/xormania/uxor/releases/download/0.3.7/install.sh | HTTP_PORT=8081 HTTPS_PORT=8444 bash -s -- my-site --template website
```

Open the printed `URL:` and edit files in the printed `Project:` directory. The default HTTPS URL is
`https://localhost:8443/`. When another project is using the default ports, pass free ports to **Bash**
on the right of the pipe. The default HTTP port is 8080, and HTTP/3 uses the chosen HTTPS port unless you
set `HTTP3_PORT` separately.

The printed Compose commands select this project's directory and clear `COMPOSE_FILE` and
`COMPOSE_PROJECT_NAME` for the duration of the command. If your browser prompts for trust, run the
printed `Local CA:` command and import the resulting public `root.crt` into the browser's trust store.

## Make your first edit

In either project, run the printed `Mate:` command. It looks up the `kbd` recipe and returns the result
as JSON.

**Blank project.** At first, visiting `/` can show Symfony’s welcome page or a 404. To serve your own
page, add `src/Controller/HelloController.php` with the contents below. Visit `/hello` at the printed
URL and look for “Hello from my app.”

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

**Website.** Open Home, About, Help and Contact through the shared Turbo Drive navigation. The theme switch
starts with the visitor's system preference and remembers their choice. The pages use the Toolkit's default
colors and typography. Change the heading in `templates/site/home.html.twig` and reload Home. Edit the
shared navigation in `templates/site/_menu.html.twig` and the routes in `src/Controller/SiteController.php`.
Set the email link in `templates/site/contact.html.twig` to your own address before sharing the site.

To stop and restart either project, run its printed `Stop:` and `Start:` commands. Reopen the printed
HTTPS URL to see your edits.

## Recover a partial installation

If Docker reports a port collision, choose free ports for the retry or use the other project's printed
`Stop:` command. If setup fails after creating files, run `Move aside:` to preserve the partial project
and then `Retry:` to reuse its original name. You can also rerun the original installation command with a
fresh name and free ports.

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
`0.3.6`. For a website, the archive supplies the application's own Composer project,
`xormania/website`, including its dependency lock, Flex recipe record and editable source.
The PHP container installs the locked dependencies, then the launcher runs the website's initial
setup. Symfony renders the site with runtime packages from `require`; UXor and Mate are development
tools. The page templates compose the released Toolkit `0.3.6` components, including
`Navbar`, `NavMenu`, `MobileNav`, `PageHeader`, `Card`, `Button` and `ThemeToggle`.
The Help page uses the Toolkit's Turbo cache helper to close expanded questions when a visitor returns with Back.
[Pinned Symfony Docker source](https://github.com/dunglas/symfony-docker/tree/138993880ccc17bc49d8ea74a0d3449c00465128)
· [Website template source](../packages/website/)

## Verify a published release

Once `0.3.7` is public, open a fresh local directory on a machine with anonymous HTTPS access and
ports 8080, 8443, 8081 and 8444 available. Run both commands under [Create a project](#create-a-project)
to verify the published installer and website archive.

1. Run each project's printed `Mate:` command. Confirm the result
   identifies the `kbd` recipe. Record the installer revision and both printed URLs.
2. As the host user, create the blank project's `HelloController.php` from the example. Visit `/hello` at its
   printed URL and confirm the response text matches the controller.
3. Open the website at its printed URL. Visit Home, About, Help and Contact and confirm each page has its
   own heading. Switch the color theme and reload another page to check that the preference persists.
   Edit the home heading and a shared navigation label on the host. Reload and confirm the new heading
   on Home and the new label on all four pages.
4. Run each project's printed `Stop:` and `Start:` commands. Reopen the same URLs and check
   the blank route, edited heading and shared navigation label again.
