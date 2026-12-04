#!/usr/bin/env bash
# Run in the new website's PHP container, after copying the starter files.
set -euo pipefail

install_website() {
    composer config extra.symfony.allow-contrib true
    composer require --no-interaction --no-progress \
        symfony/twig-bundle symfony/asset symfony/asset-mapper symfony/stimulus-bundle \
        'symfony/ux-twig-component:^3.5' 'symfonycasts/tailwind-bundle:^1.0' \
        twig/extra-bundle 'twig/html-extra:^3.24.0' 'tales-from-a-dev/twig-tailwind-extra:^1.3.0'

    local kit='https://github.com/xormania/uxor:0.3.6'
    php bin/console ux:install theme --kit="$kit" --no-interaction
    php bin/console ux:install button --kit="$kit" --no-interaction
    php bin/console importmap:require 'flowbite/dist/flowbite.min.css@^4.0.2' --no-interaction
    php bin/console tailwind:build --no-interaction
}

install_website </dev/null
