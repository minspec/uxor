<?php

declare(strict_types=1);

namespace UXor\AnalysisEvaluation;

use Symfony\Component\DependencyInjection\Container;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\HttpFoundation\Response;

require 'test-host/vendor/autoload.php';
require __DIR__.'/return_type/good.php';
require __DIR__.'/nullable_receiver/good.php';
require __DIR__.'/phpunit_narrowing/good.php';
require __DIR__.'/symfony_argument/good.php';
require __DIR__.'/semver.php';

function check(bool $passed, string $case): void
{
    if (!$passed) {
        throw new \RuntimeException('Unexpected result from '.$case);
    }
}

check(3 === Good\ReturnType\countResults(), 'countResults()');
check(null === Good\NullableReceiver\formatDate(null), 'formatDate(null)');
check('2026-01-02' === Good\NullableReceiver\formatDate(new \DateTimeImmutable('2026-01-02')), 'formatDate(date)');
check(201 === Good\PhpUnitNarrowing\readStatus(new Response(status: 201)), 'readStatus()');

$container = new Container();
$stack = new RequestStack();
$container->set('request_stack', $stack);
Good\SymfonyArgument\pushRequest($container);
check($stack->pop() instanceof Request, 'pushRequest()');

check(supportsVersion('1.2.3'), 'supportsVersion(1.2.3)');
check(!supportsVersion('2.0.0'), 'supportsVersion(2.0.0)');
echo "OK\n";
