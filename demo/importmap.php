<?php

/**
 * Returns the importmap for this application.
 *
 * - "path" is a path inside the asset mapper system. Use the
 *     "debug:asset-map" command to see the full list of paths.
 *
 * - "entrypoint" (JavaScript only) set to true for any module that will
 *     be used as an "entrypoint" (and passed to the importmap() Twig function).
 *
 * The "importmap:require" command can be used to add new entries to this file.
 */
return [
    'app' => [
        'path' => './assets/app.js',
        'entrypoint' => true,
    ],
    '@hotwired/stimulus' => [
        'version' => '3.2.2',
    ],
    '@symfony/stimulus-bundle' => [
        'path' => './vendor/symfony/stimulus-bundle/assets/dist/loader.js',
    ],
    '@hotwired/turbo' => [
        'version' => '8.0.23',
    ],
    '@symfony/ux-live-component' => [
        'path' => './vendor/symfony/ux-live-component/assets/dist/live_controller.js',
    ],
    '@symfony/ux-autocomplete' => [
        'path' => './vendor/symfony/ux-autocomplete/assets/dist/controller.js',
    ],
    '@symfony/ux-dropzone' => [
        'path' => './vendor/symfony/ux-dropzone/assets/dist/controller.js',
    ],
    'tom-select' => [
        'version' => '2.7.0',
    ],
    '@orchidjs/sifter' => [
        'version' => '1.1.0',
    ],
    '@orchidjs/unicode-variants' => [
        'version' => '1.2.2',
    ],
    '@symfony/ux-chartjs' => [
        'path' => './vendor/symfony/ux-chartjs/assets/dist/controller.js',
    ],
    'chart.js' => [
        'version' => '4.6.2',
    ],
    '@kurkle/color' => [
        'version' => '0.6.6',
    ],
    'flowbite/dist/flowbite.min.css' => [
        'version' => '4.0.2',
        'type' => 'css',
    ],
    '@tiptap/core' => [
        'version' => '3.35.0',
    ],
    '@tiptap/core/jsx-runtime' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-blockquote' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-bold' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-code' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-document' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-hard-break' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-heading' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-horizontal-rule' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-italic' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-link' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-list' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-paragraph' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-strike' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-text' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extension-underline' => [
        'version' => '3.35.0',
    ],
    '@tiptap/extensions' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/commands' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/dropcursor' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/gapcursor' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/history' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/keymap' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/model' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/schema-list' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/state' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/transform' => [
        'version' => '3.35.0',
    ],
    '@tiptap/pm/view' => [
        'version' => '3.35.0',
    ],
    'linkifyjs' => [
        'version' => '4.4.0',
    ],
    'orderedmap' => [
        'version' => '2.1.1',
    ],
    'prosemirror-commands' => [
        'version' => '1.7.2',
    ],
    'prosemirror-dropcursor' => [
        'version' => '1.8.4',
    ],
    'prosemirror-gapcursor' => [
        'version' => '1.4.1',
    ],
    'prosemirror-history' => [
        'version' => '1.5.2',
    ],
    'prosemirror-keymap' => [
        'version' => '1.2.3',
    ],
    'prosemirror-model' => [
        'version' => '1.25.13',
    ],
    'prosemirror-schema-list' => [
        'version' => '1.6.1',
    ],
    'prosemirror-state' => [
        'version' => '1.4.4',
    ],
    'prosemirror-transform' => [
        'version' => '1.12.7',
    ],
    'prosemirror-view' => [
        'version' => '1.43.0',
    ],
    'rope-sequence' => [
        'version' => '1.3.4',
    ],
    'w3c-keyname' => [
        'version' => '2.2.8',
    ],
];
