<?php

declare(strict_types=1);

namespace App\Controller\Lab;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Scenario catalog shared by the /lab/* controllers.
 */
#[Exclude]
final class LabScenarios
{
    /**
     * Scenario name => description; each scenario gets its own "/lab/<name>" route.
     */
    public const array ALL = [
        'live-modal' => 'A Modal (<dialog>) across Live re-renders, open and closed.',
        'live-table' => 'A Live table re-sorting rows that hold Dropdowns and Tooltips.',
        'live-form' => 'A form rendered by the form theme in a Live Component: changed fields are validated on the server, focus and typed values survive the re-render.',
        'live-drawer' => 'A modal Drawer across Live re-renders, and a non-modal Drawer beside the page.',
        'turbo-nav' => 'Turbo Drive visits between two pages: a data-turbo-permanent Sidebar keeps its scroll, collapsed state and current item, the theme persists, a flash toast is not duplicated, an Avatar shows its picture.',
        'turbo-stream-toast' => 'A form whose Turbo Stream response appends a Toast to the region: it appears, pauses while hovered, dismisses itself, and focus stays put.',
        'turbo-frame-detail' => 'A list and a detail Turbo Frame holding a Dropdown, reloaded several times.',
        'permanent-plus-live' => 'A Live Component inside a data-turbo-permanent element across Turbo visits.',
        'data-table-live' => 'A Live DataTable: its state in the URL across Turbo visits and Back, rows selected across pages, values the table does not accept normalized; beside it, a Turbo Frame that reloads and a region Turbo Streams replace.',
        'data-table-live-frame' => 'A Live DataTable inside a Turbo Frame that reloads: the reloaded table is live again.',
        'data-table-live-permanent' => 'A Live DataTable inside a data-turbo-permanent element: it keeps its state across Turbo visits.',
        'data-table-live-stream' => 'A Live DataTable replaced and updated by Turbo Streams: it reconnects and starts from the server state.',
        'autocomplete' => 'Autocomplete fields in a Symfony form (one choice, several, a remote search) and the Autocomplete component outside a form, across Turbo visits and Back; a reset button puts back the values rendered (?defaults=1 gives the form some), in the Symfony form and in a form of Autocomplete components, one of them outside it (the form attribute), also without the layouts\' form-reset controller (?bare=1).',
        'live-autocomplete' => 'Autocomplete fields in a Live form that re-renders.',
        'popover-turbo' => 'Popovers across Turbo visits and Back: a plain one, a group, one inside a data-turbo-permanent element, one inside a Turbo Frame that reloads, and one whose link steps a frame whose visits are promoted to history (rendered open with ?open=1).',
        'tooltip-turbo' => 'Tooltips across Turbo visits, Back and Forward: on the link that visits, on an icon button, inside a data-turbo-permanent element, inside a Turbo Frame that reloads, and on the link of a frame whose visits are promoted to history.',
        'tooltip-stream' => 'A Tooltip replaced and updated by Turbo Streams.',
        'dropdown-turbo' => 'Dropdowns across Turbo visits and Back: a plain one with a link to the other page, one inside a data-turbo-permanent element, one inside a Turbo Frame that its own menu reloads; page two waits for a stylesheet, so Turbo copies page one before its controllers disconnect. Beside a frame whose visits are promoted to history, stepped from a link in the menu or from the page\'s code, the open menu stays open; Back shows it closed.',
        'dropdown-stream' => 'A Dropdown replaced and updated by Turbo Streams while open.',
        'modal-turbo' => 'Modals across Turbo visits and Back: a plain one with a link to the other page, one inside a data-turbo-permanent element, one inside a Turbo Frame that a link in the open modal reloads; page two waits for a stylesheet, so Turbo copies page one before its controllers disconnect. Beside a frame whose visits are promoted to history, stepped from a link in the open modal or from the page\'s code, the open modal stays open; Back shows it closed.',
        'modal-stream' => 'A Modal replaced and updated by Turbo Streams while open.',
        'drawer-turbo' => 'Drawers across Turbo visits and Back: a plain one with a link to the other page, one inside a data-turbo-permanent element, one inside a Turbo Frame that a link in the open drawer reloads; page two waits for a stylesheet, so Turbo copies page one before its controllers disconnect. Beside a frame whose visits are promoted to history, stepped from a link in the open drawer or from the page\'s code, the open drawer stays open; Back shows it closed.',
        'drawer-stream' => 'A Drawer replaced and updated by Turbo Streams while open.',
        'calendar-turbo' => 'Calendars in a GET form (one date, a range, several dates) across Turbo visits and Back, one inside a data-turbo-permanent element, one inside a Turbo Frame that reloads.',
        'live-calendar' => 'Calendars bound to Live Component properties: a date, a range, bounds and a locale changed by the server.',
        'date-picker-turbo' => 'Date pickers across Turbo visits and Back: one in a GET form, one inside a data-turbo-permanent element, one inside a Turbo Frame that reloads, beside a frame whose visits are promoted to history.',
        'live-date-picker' => 'Date pickers in a Live form through the form theme: each pick reaches the server, and the end date follows the start.',
        'chart-turbo' => 'Charts across Turbo visits and Back: a bar chart, a doughnut in a card, one inside a data-turbo-permanent element, one inside a Turbo Frame that reloads; each follows the theme.',
        'chart-stream' => 'A Chart replaced and updated by Turbo Streams.',
        'live-chart' => 'A Chart in a Live Component whose data changes: the chart updates in place and keeps the theme.',
        'chart-points' => 'Charts whose category data come as points, without labels: vertical bars ({x: label, y: value}) and horizontal bars ({y: label, x: value}); their tables list every label.',
        'dropzone-turbo' => 'Dropzones across Turbo visits and Back (one file, several files), one inside a data-turbo-permanent element, and one in a multipart form inside a Turbo Frame that reloads and submits.',
        'dropzone-stream' => 'A Dropzone replaced and updated by Turbo Streams.',
        'dropzone-events' => 'A Dropzone given a controller of the page: its actions, values and target reach it.',
        'dropzone-form' => 'A Symfony form with DropzoneType fields posted through Turbo (303, or 422 with the errors), next to a Live Component whose re-renders leave the picked files alone.',
        'live-dropzone' => 'Files uploaded from a Live Component through a files action: re-renders leave the picked files alone, and each upload gives a fresh zone.',
        'dropzone-options' => 'Dropzones with the options of UX Dropzone 3.8: zones capped at two files (one also limited to images), zones whose preview comes from a template (one file, several files, one in a POST form across Turbo visits and Back), and a templated zone replaced and updated by Turbo Streams.',
        'editor-turbo' => 'Editors across Turbo visits and Back: a Symfony form posted through Turbo (303, or 422 with the errors), one inside a data-turbo-permanent element, one inside a Turbo Frame that reloads.',
        'live-editor' => 'An Editor bound to a Live Component property: unrelated re-renders leave the typing alone, a save reads the content, a reset from the server replaces it.',
        'turbo-restore' => 'Overlays left open when a link inside them visits another page, and a tooltip shown on such a link: Back shows them closed and working, also when the next page waits for a new stylesheet (Turbo then caches the page before the controllers disconnect). A toast outside the permanent region is not shown again on Back. Beside a frame whose visits are promoted to history, an open menu and the toast stay on screen; Back shows the menu closed and the toast gone.',
        'markdown-turbo' => 'Markdown editors across Turbo visits and Back: a Symfony form posted through Turbo (303, or 422 with the errors), one inside a data-turbo-permanent element, one inside a Turbo Frame that reloads.',
        'form-back' => 'What Back shows in a form, a GET one (/lab/form-back/get) and a POST one (/lab/form-back/post), each with a text field, an Autocomplete and a DatePicker rendered with the values of the URL: after a Turbo visit and Back, the GET form shows the values of the URL, the POST form what was typed and picked.',
        'data-table-frame' => 'A DataTable in its Turbo Frame: search, filter, sort, page and page size each add a history entry that Back and Forward walk through, in the same document.',
        'side-nav' => 'A multi-level SideNav across Turbo visits, Back and reloads: the open branches hold, the branch of the current page opens, and the keyboard moves through the tree.',
        'section-nav' => 'A SectionNav (one page per section) across Turbo visits, Back, Forward and reloads, rendered by each page and inside a data-turbo-permanent element; next to vertical Tabs that switch panels in place, with the keyboard of the tabs pattern.',
        'mobile-nav' => 'A MobileNav holding a SideNav, the same tree beside the page on wide screens: the drawer opens from the menu button and closes on Escape, the backdrop, a link, Turbo visits, Back and Forward; the two trees share their open branches.',
        'value-matrix' => 'The value matrix (tests/e2e/lab.value-matrix.spec.ts): every widget holding a value or a state the user changes (the fields of a GET and of a POST form, autocomplete, date picker, calendar, editor, Markdown editor, dropzone, tabs, the overlays, a tree, the theme toggle), four times on each page: rendered by the page, in a Turbo Frame that reloads, in a region Turbo Streams replace and update, and inside a data-turbo-permanent element.',
        'live-values' => 'The value matrix\'s widgets in a Live Component: a server action sets every property, which each widget then shows; the open overlays, the selected tab, the open branch and the focus stay.',
        'nav-menu' => 'A Navbar whose NavMenu opens submenus, nested two levels deep, as a disclosure navigation; the same menu in a MobileNav on small screens, and a second one in a data-turbo-permanent Navbar: the current page and its submenus are marked, the keyboard, a click outside and Turbo visits, Back and Forward close them.',
        'primitives' => 'The seven interactive primitives (Accordion, CommandPalette, ConfirmDialog, CopyButton, PasswordInput, SegmentedControl, Stepper) and uxor-ephemeral across Turbo Drive visits, slow Back, Forward, promoted Turbo Frame advance, data-turbo-permanent, frame reload, Turbo Stream replace/update, and GET form reset.',
        'live-primitives' => 'The seven interactive primitives inside a Live Component across re-renders and server-driven prop updates.',
    ];

    public const array ITEMS = ['apple' => 'Apple', 'banana' => 'Banana', 'cherry' => 'Cherry'];

}
