<?php

namespace App\UXor\MarkdownEditor;

use Symfony\UX\LiveComponent\Attribute\LiveProp;

/**
 * Accessible label, placeholder, toolbar, counter, and pending-status copy for {@see MarkdownEditor}.
 */
trait MarkdownEditorLabelsTrait
{
    /** The textarea's accessible name, when no label points at it. */
    #[LiveProp]
    public ?string $label = null;

    /** A text shown while the textarea is empty. */
    #[LiveProp]
    public ?string $placeholder = null;

    /** The counter's text: `%count%` and `%max%` are replaced. */
    #[LiveProp]
    public string $counterText = '%count% / %max% characters';

    /** The toolbar's accessible name. */
    #[LiveProp]
    public string $toolbarLabel = 'Formatting';

    /** Local status text revealed while a preview request exceeds `--uxor-loading-delay`. */
    #[LiveProp]
    public string $pendingText = 'Preparing preview…';
}
