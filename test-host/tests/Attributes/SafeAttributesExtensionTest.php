<?php

declare(strict_types=1);

namespace App\Tests\Attributes;

use App\UXor\Attributes\SafeAttributesExtension;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\Attributes\TestWith;
use PHPUnit\Framework\TestCase;
use Symfony\UX\TwigComponent\ComponentAttributes;
use Twig\Environment;
use Twig\Loader\ArrayLoader;
use Twig\Markup;
use Twig\Runtime\EscaperRuntime;

final class SafeAttributesExtensionTest extends TestCase
{
    #[DataProvider('safeUrlCases')]
    public function testSafeUrlAppliesLinkAndHttpPolicies(mixed $input, string $policy, ?string $fallback, ?string $expected): void
    {
        self::assertSame($expected, SafeAttributesExtension::safeUrl($input, $policy, $fallback));
    }

    /** @return iterable<string, array{mixed, string, ?string, ?string}> */
    public static function safeUrlCases(): iterable
    {
        yield 'null returns null' => [null, 'link', '#', null];
        yield 'empty string returns fallback in http' => ['', 'http', null, null];
        yield 'whitespace string returns fallback in http' => ["  \t\n ", 'http', null, null];
        yield 'empty string returns fallback in link' => ['', 'link', '#', '#'];
        yield 'whitespace string returns null fallback in link' => ['   ', 'link', null, null];
        yield 'relative path allowed in link' => ['/dashboard?tab=1', 'link', '#', '/dashboard?tab=1'];
        yield 'relative path allowed in http' => ['../docs/guide', 'http', null, '../docs/guide'];
        yield 'fragment allowed' => ['#section', 'link', '#', '#section'];
        yield 'https allowed in both' => ['https://example.com/a', 'http', null, 'https://example.com/a'];
        yield 'mailto allowed in link' => ['mailto:hi@example.com', 'link', '#', 'mailto:hi@example.com'];
        yield 'tel allowed in link' => ['tel:+15551234', 'link', '#', 'tel:+15551234'];
        yield 'mailto rejected in http' => ['mailto:hi@example.com', 'http', null, null];
        yield 'tel rejected in http with hash fallback' => ['tel:+15551234', 'http', '#', '#'];
        yield 'javascript rejected' => ['javascript:alert(1)', 'link', '#', '#'];
        yield 'mixed-case obfuscated javascript rejected' => [" \x01JaVa\tScRi\nPt:alert(1)", 'link', '#', '#'];
        yield 'data uri rejected in image policy' => ['data:text/html,<script>alert(1)</script>', 'http', null, null];
        yield 'vbscript rejected' => ['vbscript:msgbox(1)', 'link', '#', '#'];
        yield 'same_origin allows root path' => ['/', 'same_origin', null, '/'];
        yield 'same_origin allows app-local path with query and fragment' => ['/actions/delete?next=https://evil.example#top', 'same_origin', null, '/actions/delete?next=https://evil.example#top'];
        yield 'same_origin allows fragment placeholder' => ['#', 'same_origin', null, '#'];
        yield 'same_origin allows query-relative path' => ['?step=2', 'same_origin', null, '?step=2'];
        yield 'same_origin allows dot-relative path with colon' => ['./a:b', 'same_origin', null, './a:b'];
        yield 'same_origin rejects empty string' => ['', 'same_origin', null, null];
        yield 'same_origin rejects whitespace' => [" \t\n ", 'same_origin', null, null];
        yield 'same_origin rejects cross-origin https' => ['https://evil.example/steal', 'same_origin', null, null];
        yield 'same_origin rejects http downgrade' => ['http://app.example/logout', 'same_origin', null, null];
        yield 'same_origin rejects changed port' => ['https://app.example:8443/logout', 'same_origin', null, null];
        yield 'same_origin rejects absolute url' => ['https://app.example/logout', 'same_origin', null, null];
        yield 'same_origin rejects scheme-relative' => ['//evil.example/steal', 'same_origin', null, null];
        yield 'same_origin rejects triple-slash network path' => ['///evil.example/steal', 'same_origin', null, null];
        yield 'same_origin rejects leading-space scheme-relative' => ['  //evil.example/steal', 'same_origin', null, null];
        yield 'same_origin rejects C0-prefixed scheme-relative' => ["\x01//evil.example/steal", 'same_origin', null, null];
        yield 'same_origin rejects tab-obfuscated scheme-relative' => ["/\t/evil.example/steal", 'same_origin', null, null];
        yield 'same_origin rejects newline-obfuscated scheme-relative' => ["/\n/evil.example/steal", 'same_origin', null, null];
        yield 'same_origin rejects double backslash' => ['\\\\evil.example/steal', 'same_origin', null, null];
        yield 'same_origin rejects slash backslash' => ['/\\evil.example/steal', 'same_origin', null, null];
        yield 'same_origin rejects backslash slash' => ['\\/evil.example/steal', 'same_origin', null, null];
        yield 'same_origin rejects leading backslash' => ['\\evil.example/steal', 'same_origin', null, null];
        yield 'same_origin rejects CR-obfuscated slash backslash' => ["/\r\\evil.example/steal", 'same_origin', null, null];
        yield 'same_origin rejects javascript scheme' => ['javascript:alert(1)', 'same_origin', null, null];
        yield 'same_origin rejects mailto' => ['mailto:hi@example.com', 'same_origin', null, null];
        yield 'same_origin rejects blob' => ['blob:https://app.example/1', 'same_origin', null, null];
    }

    public function testUnknownPolicyThrows(): void
    {
        $this->expectException(\InvalidArgumentException::class);
        SafeAttributesExtension::safeUrl('/ok', 'unknown');
    }

    public function testSafeAttributesStripsHandlersAndSanitizesUrlAttributes(): void
    {
        $raw = new ComponentAttributes([
            'id' => 'demo',
            'class' => 'text-body',
            'onclick' => 'alert(1)',
            ' ONMOUSEOVER' => 'alert(2)',
            'srcset' => 'evil.jpg 2x',
            'PING' => 'https://tracker.example',
            'href' => " \tjavascript:alert(1)",
            'FormAction' => 'https://example.com/submit',
            'src' => 'javascript:alert(1)',
            'disabled' => true,
            'data-keep' => 'yes',
        ], new EscaperRuntime());

        $safe = SafeAttributesExtension::safeAttributes($raw);

        self::assertSame([
            'id' => 'demo',
            'class' => 'text-body',
            'href' => '#',
            'FormAction' => 'https://example.com/submit',
            'src' => null,
            'disabled' => true,
            'data-keep' => 'yes',
        ], $safe->all());
    }

    public function testSafeAttributesHonorsExactAndPrefixExcludes(): void
    {
        $raw = new ComponentAttributes([
            'class' => 'w-full',
            "\x01As" => 'button',
            'href' => 'https://evil.example',
            'data-turbo' => 'true',
            ' Data-Turbo-Frame' => 'modal',
            'data-turbostream' => 'ok',
            'data-keep' => 'ok',
        ], new EscaperRuntime());

        $safe = SafeAttributesExtension::safeAttributes($raw, [' AS ', 'href', 'data-turbo', ' DATA-Turbo-* ', ' ', '*']);

        self::assertSame([
            'class' => 'w-full',
            'data-turbostream' => 'ok',
            'data-keep' => 'ok',
        ], $safe->all());
    }

    public function testEmptyAttributesKeepTheirOriginalTypeAndBag(): void
    {
        $empty = new ComponentAttributes([], new EscaperRuntime());

        self::assertSame($empty, SafeAttributesExtension::safeAttributes($empty));
        self::assertSame([], SafeAttributesExtension::safeAttributes([]));
    }

    /**
     * @param array<string, mixed> $raw
     * @param array<string, mixed> $expected
     */
    #[TestWith([
        ['href' => false, 'formaction' => true, 'src' => null],
        ['href' => false, 'formaction' => true, 'src' => null],
    ], 'booleans and null pass through')]
    #[TestWith([
        ["\x01HREF" => 'mailto:hi@example.com', ' FormAction' => 'javascript:alert(1)', 'SRC' => 'mailto:hi@example.com'],
        ["\x01HREF" => 'mailto:hi@example.com', ' FormAction' => '#', 'SRC' => null],
    ], 'normalized names select the policy and original keys survive')]
    public function testUrlAttributeValues(array $raw, array $expected): void
    {
        self::assertSame($expected, SafeAttributesExtension::safeAttributes($raw));
    }

    public function testMarkupValuesAreUnwrappedToPlainStrings(): void
    {
        $markup = new Markup('/account?next=1', 'UTF-8');
        $result = SafeAttributesExtension::safeUrl($markup);
        self::assertIsString($result);
        self::assertSame('/account?next=1', $result);

        $attrs = SafeAttributesExtension::safeAttributes(new ComponentAttributes([
            'href' => new Markup('https://example.com', 'UTF-8'),
        ], new EscaperRuntime()));
        self::assertIsString($attrs->all()['href']);
        self::assertSame('https://example.com', $attrs->all()['href']);
    }

    public function testTwigCanExcludeKeysTakenFromAnotherArray(): void
    {
        $twig = new Environment(new ArrayLoader([
            'keys' => "{{ attrs|uxor_safe_attributes(omitted|keys)|keys|join(',') }}",
        ]));
        $twig->addExtension(new SafeAttributesExtension());
        $omitted = [42 => true, 'title' => true];

        self::assertSame('007,-1', $twig->render('keys', [
            'attrs' => [42 => 'blue', '007' => 'red', -1 => 'green', 'title' => 'remove'],
            'omitted' => $omitted,
        ]));
        self::assertSame('', $twig->render('keys', ['attrs' => [], 'omitted' => $omitted]));
    }

    public function testSafeAttributesAlsoSanitizesPlainArrays(): void
    {
        $safe = SafeAttributesExtension::safeAttributes([
            42 => 'retained',
            '007' => 'padded',
            -1 => 'excluded',
            'class' => 'extra',
            'for' => 'ignored',
            'onclick' => 'alert(1)',
            'ping' => 'https://tracker.example',
            'href' => 'javascript:alert(1)',
            'data-note' => 'kept',
            'hidden' => true,
        ], ['class', 'for', '-1']);

        self::assertSame([
            42 => 'retained',
            '007' => 'padded',
            'href' => '#',
            'data-note' => 'kept',
            'hidden' => true,
        ], $safe);
    }
}
