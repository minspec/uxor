#!/bin/sh
# Temporary (see "about" in firefox-override.json). Inside UXor's pinned Playwright image, before the browser server:
# the Firefox build firefox-override.json pins, checked by its SHA-256 and BuildID, takes the place of the build this
# Playwright version launches; then the arguments run (the server). The shipped build stays beside it, renamed.
#   docker run ... -v <checkout>/tools/ci/firefox-override.json:/opt/uxor-firefox/firefox-override.json:ro \
#       -v <checkout>/tools/ci/firefox-override.sh:/opt/uxor-firefox/firefox-override.sh:ro \
#       <image> sh /opt/uxor-firefox/firefox-override.sh npx -y playwright@<version> run-server ...
set -eu
pin=$(dirname "$0")/firefox-override.json
field() { node -p "require(process.argv[1]).$1" "$pin"; }
replaces=$(field replaces) revision=$(field revision) url=$(field url) sha256=$(field sha256) build=$(field buildId)
browsers=${PLAYWRIGHT_BROWSERS_PATH:-/ms-playwright}
zip=$(mktemp)
curl -fsSL --retry 3 -o "$zip" "$url"
echo "$sha256  $zip" | sha256sum -c --status - || { echo "firefox-override: $url does not have SHA-256 $sha256" >&2; exit 1; }
mkdir -p "$browsers/firefox-$revision"
# unzip is not in the image; Python's zipfile keeps neither modes nor links by itself
python3 -I - "$zip" "$browsers/firefox-$revision" <<'PY'
import os, stat, sys, zipfile
archive, dest = zipfile.ZipFile(sys.argv[1]), sys.argv[2]
for info in archive.infolist():
    mode, path = (info.external_attr >> 16) & 0xFFFF, os.path.join(dest, info.filename)
    if stat.S_ISLNK(mode):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(archive.read(info).decode(), path)
        continue
    archive.extract(info, dest)
    if mode & 0o777:
        os.chmod(path, mode & 0o777)
PY
rm -f "$zip"
grep -qx "BuildID=$build" "$browsers/firefox-$revision/firefox/application.ini" \
    || { echo "firefox-override: the archive's BuildID is not $build" >&2; exit 1; }
touch "$browsers/firefox-$revision/INSTALLATION_COMPLETE" "$browsers/firefox-$revision/DEPENDENCIES_VALIDATED"
mv "$browsers/firefox-$replaces" "$browsers/firefox-$replaces.shipped"
ln -s "firefox-$revision" "$browsers/firefox-$replaces"
echo "firefox-override: Firefox r$revision (BuildID $build) runs in place of r$replaces" >&2
exec "$@"
