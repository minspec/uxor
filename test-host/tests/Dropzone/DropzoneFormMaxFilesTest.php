<?php

namespace App\Tests\Dropzone;

use App\Tests\Dropzone\Support\DropzoneOptionsTestCase;

/**
 * Boolean `maxFiles` handling on the Dropzone component and the Symfony form `max_files` option (both controller
 * rendering and server-side Count constraint enforcement).
 */
final class DropzoneFormMaxFilesTest extends DropzoneOptionsTestCase
{
    /** Twig writes true as "1", which the digits would accept: a boolean is never a limit. */
    public function testTrueIsNotALimit(): void
    {
        $zone = $this->zone($this->renderTwigComponent('Dropzone', ['multiple' => true, 'maxFiles' => true])->toString());

        self::assertNull($zone->attr(self::MAX_FILES));
    }

    public function testTheFormOptionMaxFilesReachesTheController(): void
    {
        $zone = $this->zone($this->renderForm(['multiple' => true, 'max_files' => 3]));

        self::assertSame('3', $zone->attr(self::MAX_FILES));
    }

    public function testAFormFieldWithoutMaxFilesHasNoLimit(): void
    {
        $zone = $this->zone($this->renderForm(['multiple' => true]));

        self::assertNull($zone->attr(self::MAX_FILES));
    }

    public function testMaxFilesRefusesASubmitOverTheLimitOnTheServer(): void
    {
        $over = $this->submit(['multiple' => true, 'max_files' => 3], 4);
        self::assertFalse($over->isValid());
        self::assertCount(1, $over->getErrors(true));

        self::assertTrue($this->submit(['multiple' => true, 'max_files' => 3], 3)->isValid());
    }
}
