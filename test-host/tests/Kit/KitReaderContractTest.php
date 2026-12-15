<?php

declare(strict_types=1);

namespace App\Tests\Kit;

use App\Tests\Support\HostServices;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;
use Symfony\UX\Toolkit\Recipe\Recipe;
use UXor\Kit\KitReader;

/**
 * Verifies KitReader manifest loading before/after getKit() and README example heading and option-key contracts.
 */
final class KitReaderContractTest extends KernelTestCase
{
    use HostServices;

    public function testManifestMatchesBeforeAndAfterLoadingTheWholeKit(): void
    {
        $kitDir = \dirname(__DIR__, 3);
        $before = new KitReader($kitDir);
        $manifestBefore = $before->getManifest();

        $after = new KitReader($kitDir);
        $kit = $after->getKit();
        $manifestAfter = $after->getManifest();

        self::assertSame($kit->manifest, $manifestAfter);
        self::assertSame($manifestBefore->name, $manifestAfter->name);
        self::assertSame($manifestBefore->homepage, $manifestAfter->homepage);
    }

    public function testExamplesHandleNoHeadingTitleOnlyDuplicatesAndNumericOptionKeys(): void
    {
        $reader = self::hostKitReader();
        $button = $reader->getRecipe('button');
        self::assertNotNull($button);

        $doc = <<<'MD'
```twig {"preview": true, "42": "forty-two", "007": "bond"}
<twig:Button>No heading</twig:Button>
```

# Button

```twig {"preview": true}
<twig:Button>Under title</twig:Button>
```

## Sizes

```twig {"preview": true}
<twig:Button size="sm">First</twig:Button>
```

## Sizes

```twig {"preview": true}
<twig:Button size="lg">Second</twig:Button>
```

## ---

```twig {"preview": false}
<twig:Button>Punctuation heading</twig:Button>
```
MD;

        $examples = $reader->getExamples(new Recipe($button->name, $button->absolutePath, $button->manifest, $doc));

        self::assertSame(['default', 'default-2', 'sizes', 'sizes-2', 'default-3'], array_column($examples, 'id'));
        self::assertSame('forty-two', $examples[0]['options'][42]);
        self::assertSame('bond', $examples[0]['options']['007']);
        self::assertCount(4, $reader->getPreviewExamples(new Recipe($button->name, $button->absolutePath, $button->manifest, $doc)));
    }
}
