<?php

namespace App\UXor\Editor;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Collapses HTML white space the way ProseMirror (white space not preserved) reads it, so the stored HTML
 * matches the editor's live character counter without altering browser rendering.
 */
#[Exclude]
final class EditorWhitespaceNormalizer
{
    /** The blocks whose tag boundaries trim adjacent HTML white space. */
    private const BLOCKS = ['body', 'p', 'h2', 'h3', 'ul', 'ol', 'li', 'blockquote', 'hr'];

    public static function normalize(string $html): string
    {
        if ('' === $html) {
            return '';
        }

        $document = \Dom\HTMLDocument::createEmpty('UTF-8');
        $body = $document->createElement('body');
        $document->appendChild($body);
        $body->innerHTML = $html;

        /** @var list<array{\Dom\Node, bool}> $stack */
        $stack = [[$body, false]];
        $lineStart = true;
        /** @var \Dom\Text|null $lastText */
        $lastText = null;

        while ([] !== $stack) {
            [$node, $leaving] = array_pop($stack);
            if ($leaving) {
                self::trimTrailingSpace($lastText);
                $lastText = null;
                $lineStart = true;
                continue;
            }
            if ($node instanceof \Dom\Text) {
                [$lastText, $lineStart] = self::normalizeTextNode($node, $lastText, $lineStart);
                continue;
            }
            if ($node instanceof \Dom\Element) {
                [$lastText, $lineStart] = self::enterElement($node, $stack, $lastText, $lineStart);
            }
        }

        return $body->innerHTML;
    }

    /**
     * @param list<array{\Dom\Node, bool}> $stack
     *
     * @return array{\Dom\Text|null, bool}
     */
    private static function enterElement(\Dom\Element $element, array &$stack, ?\Dom\Text $lastText, bool $lineStart): array
    {
        $name = strtolower($element->localName);
        if (\in_array($name, self::BLOCKS, true)) {
            self::trimTrailingSpace($lastText);
            $lastText = null;
            $lineStart = true;
            $stack[] = [$element, true];
        } elseif ('br' === $name) {
            return [null, true];
        }

        for ($child = $element->lastChild; null !== $child; $child = $child->previousSibling) {
            $stack[] = [$child, false];
        }

        return [$lastText, $lineStart];
    }

    /**
     * @return array{\Dom\Text|null, bool}
     */
    private static function normalizeTextNode(\Dom\Text $node, ?\Dom\Text $lastText, bool $lineStart): array
    {
        $text = preg_replace('~[ \t\n\r\f]+~', ' ', $node->data) ?? $node->data;
        if ($lineStart) {
            $text = ltrim($text, ' ');
        }
        $node->data = $text;
        if ('' === $text) {
            return [$lastText, $lineStart];
        }

        return [$node, str_ends_with($text, ' ')];
    }

    private static function trimTrailingSpace(?\Dom\Text $node): void
    {
        if (null !== $node) {
            $node->data = rtrim($node->data, ' ');
        }
    }
}
