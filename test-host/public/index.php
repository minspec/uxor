<?php

use App\Kernel;

require_once dirname(__DIR__).'/vendor/autoload_runtime.php';

return static function (array $context): Kernel {
    $env = $context['APP_ENV'] ?? null;
    if (!\is_string($env) || '' === $env) {
        throw new LogicException('Expected non-empty string APP_ENV in runtime context.');
    }

    return new Kernel($env, (bool) ($context['APP_DEBUG'] ?? false));
};
