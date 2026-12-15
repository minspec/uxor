<?php

declare(strict_types=1);

namespace UXor\AnalysisEvaluation;

use PHPUnit\Framework\Assert;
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

Assert::assertSame(3, Good\ReturnType\countResults());
Assert::assertNull(Good\NullableReceiver\formatDate(null));
Assert::assertSame('2026-01-02', Good\NullableReceiver\formatDate(new \DateTimeImmutable('2026-01-02')));
Assert::assertSame(201, Good\PhpUnitNarrowing\readStatus(new Response(status: 201)));

$container = new Container();
$stack = new RequestStack();
$container->set('request_stack', $stack);
Good\SymfonyArgument\pushRequest($container);
Assert::assertInstanceOf(Request::class, $stack->pop());

Assert::assertTrue(supportsVersion('1.2.3'));
Assert::assertFalse(supportsVersion('2.0.0'));
echo "OK\n";
