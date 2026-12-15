<?php

declare(strict_types=1);

namespace UXor\AnalysisEvaluation;

use App\UXor\Editor\EditorType;
use App\UXor\MarkdownEditor\MarkdownType;
use Symfony\Component\Form\FormFactoryInterface;

use function PHPStan\Testing\assertType;

function editorData(FormFactoryInterface $factory): void
{
    assertType('string|null', $factory->createNamed('body', EditorType::class)->getData());
    assertType('string|null', $factory->createNamed('body', MarkdownType::class)->getData());
}
