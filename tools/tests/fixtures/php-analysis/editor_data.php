<?php

declare(strict_types=1);

namespace UXor\AnalysisEvaluation;

use App\UXor\Editor\EditorType;
use App\UXor\MarkdownEditor\MarkdownType;
use Symfony\Component\Form\FormFactoryInterface;

use function PHPStan\dumpType;

function editorData(FormFactoryInterface $factory): void
{
    // Require both type observations in the report, including when a fixture disappears.
    dumpType($factory->createNamed('body', EditorType::class)->getData());
    dumpType($factory->createNamed('body', MarkdownType::class)->getData());
}
