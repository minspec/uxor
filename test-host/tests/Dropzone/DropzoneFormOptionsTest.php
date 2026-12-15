<?php

namespace App\Tests\Dropzone;

use App\Tests\Dropzone\Support\DropzoneOptionsTestCase;
use PHPUnit\Framework\Attributes\DataProvider;
use Symfony\Component\DomCrawler\Crawler;

/**
 * The UX Dropzone `maxFiles` component prop passed to the controller: positive integer digits render on a `multiple`
 * zone, non-digits and hostile markup render no limit, and Stringable values are checked and written as the same text.
 */
final class DropzoneFormOptionsTest extends DropzoneOptionsTestCase
{
    /**
     * The limit renders, as written, only on a `multiple` zone and only when `maxFiles` is not a boolean and its text is a
     * positive integer's digits (/^[1-9][0-9]*$/): `:maxFiles="3"` gives an int, a plain `maxFiles="3"` a string.
     *
     * @return iterable<string, array{mixed, string}>
     */
    public static function limits(): iterable
    {
        yield 'int' => [3, '3'];
        yield 'digits' => ['3', '3'];
        yield 'several digits' => [12, '12'];
        yield 'float with no fraction (its text is 3)' => [3.0, '3'];
        yield 'Stringable whose text is 3' => [self::text('3'), '3'];
        yield 'float in exponent form whose text is 1000' => [1e3, '1000'];
        // digits only, as written, even beyond PHP_INT_MAX: the attribute never holds anything else
        yield 'digits beyond PHP_INT_MAX' => ['99999999999999999999', '99999999999999999999'];
    }

    #[DataProvider('limits')]
    public function testAMultipleDropzoneGivesTheControllerItsMaxFiles(mixed $value, string $expected): void
    {
        $zone = $this->zone($this->renderTwigComponent('Dropzone', ['multiple' => true, 'maxFiles' => $value])->toString());

        self::assertSame($expected, $zone->attr(self::MAX_FILES));
    }

    /** @return iterable<string, array{mixed}> */
    public static function singleFileLimits(): iterable
    {
        yield 'int' => [3];
        yield 'digits' => ['3'];
    }

    #[DataProvider('singleFileLimits')]
    public function testASingleFileDropzoneHasNoMaxFiles(mixed $value): void
    {
        $zone = $this->zone($this->renderTwigComponent('Dropzone', ['multiple' => false, 'maxFiles' => $value])->toString());

        self::assertNull($zone->attr(self::MAX_FILES));
    }

    public function testWithoutMaxFilesTheControllerHasNoLimit(): void
    {
        $zone = $this->zone($this->renderTwigComponent('Dropzone', ['multiple' => true])->toString());

        self::assertNull($zone->attr(self::MAX_FILES));
    }

    /**
     * Not a positive integer's digits: no limit at all, and the prop is not passed on as an attribute either. No
     * HostileProps entry covers this prop, so the markup cases also check that no element of theirs (by selector) is
     * in the output: escaped text inside an attribute value is not markup.
     *
     * @return iterable<string, array{mixed, list<string>}>
     */
    public static function notALimit(): iterable
    {
        yield 'zero' => [0, []];
        yield 'zero as text' => ['0', []];
        yield 'negative' => [-1, []];
        yield 'negative as text' => ['-1', []];
        yield 'fraction' => [2.5, []];
        yield 'decimal text' => ['3.0', []];
        yield 'leading space' => [' 3', []];
        yield 'leading zero' => ['03', []];
        yield 'trailing letters' => ['3abc', []];
        // a regular expression's `$` also matches before a final line break: the limit must be the digits alone
        yield 'trailing line break' => ["3\n", []];
        yield 'leading line break' => ["\n3", []];
        yield 'trailing carriage return' => ["3\r", []];
        yield 'Stringable ending in a line break' => [self::text("3\n"), []];
        yield 'float whose text has an exponent' => [1e20, []];
        yield 'word' => ['three', []];
        yield 'null' => [null, []];
        yield 'false' => [false, []];
        yield 'list' => [[3], []];
        yield 'markup' => ['<b>3</b>', ['b']];
        yield 'attribute breakout' => ['3" onclick="x', ['[onclick]']];
        yield 'script' => ['3"><script>alert(1)</script>', ['script']];
    }

    /** @param list<string> $absent selectors of the elements the value's markup must not create */
    #[DataProvider('notALimit')]
    public function testAMaxFilesThatIsNotAPositiveIntegerRendersNoLimit(mixed $value, array $absent): void
    {
        $html = $this->renderTwigComponent('Dropzone', ['multiple' => true, 'maxFiles' => $value])->toString();

        $crawler = new Crawler($html);
        self::assertNull($this->zone($html)->attr(self::MAX_FILES));
        self::assertCount(0, $crawler->filter('[maxfiles], [max-files]'), 'maxFiles is a prop, not an attribute to pass on');
        foreach ($absent as $selector) {
            self::assertCount(0, $crawler->filter($selector), "no {$selector} element: {$html}");
        }
    }

    /** @return iterable<string, array{int}> */
    public static function readsBeforeTheTextChanges(): iterable
    {
        foreach ([1, 2, 3, 4] as $reads) {
            yield "digits for {$reads} reads" => [$reads];
        }
    }

    /**
     * What the rule checked is what the attribute holds: an object whose text turns to markup after some reads (the
     * component's mount reads it too, so several counts are tried) gives the limit 3 or none, never the later text.
     */
    #[DataProvider('readsBeforeTheTextChanges')]
    public function testAMaxFilesIsCheckedAndWrittenAsTheSameText(int $reads): void
    {
        $changing = new class($reads) implements \Stringable {
            public function __construct(private int $left)
            {
            }

            public function __toString(): string
            {
                return $this->left-- > 0 ? '3' : '3"><b>x</b>';
            }
        };
        $html = $this->renderTwigComponent('Dropzone', ['multiple' => true, 'maxFiles' => $changing])->toString();

        $value = $this->zone($html)->attr(self::MAX_FILES);
        self::assertTrue(null === $value || '3' === $value, 'the limit is the text the rule checked, or none: '.var_export($value, true));
        self::assertCount(0, (new Crawler($html))->filter('b'));
    }
}
