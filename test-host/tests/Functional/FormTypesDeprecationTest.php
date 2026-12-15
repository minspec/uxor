<?php

namespace App\Tests\Functional;

use App\Tests\Support\HostServices;
use PHPUnit\Framework\Attributes\DataProvider;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;
use Symfony\Component\Form\FormTypeInterface;

/**
 * Every form type of the test host builds, and gives its view, without a deprecation: a package update that deprecates an
 * option the test host passes (UX Dropzone's `attr.placeholder`) fails here, not only in a log. The deprecation is
 * triggered inside the vendor's option normalizer, which PHPUnit counts as indirect and this suite ignores
 * (`ignoreIndirectDeprecations`), so the test collects them itself.
 */
final class FormTypesDeprecationTest extends KernelTestCase
{
    use HostServices;

    /** @return iterable<string, array{class-string<FormTypeInterface<mixed>>}> */
    public static function formTypes(): iterable
    {
        foreach (glob(\dirname(__DIR__, 2).'/src/Form/*.php') ?: [] as $file) {
            $class = 'App\\Form\\'.basename($file, '.php');
            // every file of src/Form is a form type: one that is not fails here rather than being left out
            self::assertTrue(class_exists($class) && is_subclass_of($class, FormTypeInterface::class), $class.' is not a form type');
            yield basename($file, '.php') => [$class];
        }
    }

    /** @param class-string<FormTypeInterface<mixed>> $class */
    #[DataProvider('formTypes')]
    public function testTheFormTypeBuildsWithoutADeprecation(string $class): void
    {
        $factory = self::hostFormFactory();

        $deprecations = [];
        set_error_handler(static function (int $level, string $message) use (&$deprecations): bool {
            $deprecations[] = $message;

            return true;
        }, \E_USER_DEPRECATED | \E_DEPRECATED);
        try {
            $factory->create($class)->createView();
        } finally {
            restore_error_handler();
        }

        self::assertSame([], $deprecations, $class);
    }
}
