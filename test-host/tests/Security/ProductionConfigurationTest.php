<?php

namespace App\Tests\Security;

use App\Kernel;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\TestCase;

final class ProductionConfigurationTest extends TestCase
{
    #[DataProvider('productionBootCases')]
    public function testProductionAlwaysRefusesToBoot(bool $debug, #[\SensitiveParameter] ?string $secret): void
    {
        $this->expectException(\LogicException::class);
        $this->expectExceptionMessage('development-only');

        self::withAppSecret($secret, static function () use ($debug): void {
            (new Kernel('prod', $debug))->boot();
        });
    }

    /** @return iterable<string, array{bool, string|null}> */
    public static function productionBootCases(): iterable
    {
        yield 'non-debug without secret' => [false, null];
        yield 'non-debug with strong secret' => [false, str_repeat('a', 64)];
        yield 'debug with strong secret' => [true, str_repeat('b', 64)];
    }

    public function testDockerfileKeepsOnlyDigestPinnedDevelopmentStages(): void
    {
        $dockerfile = (string) file_get_contents(\dirname(__DIR__, 2).'/Dockerfile');

        self::assertMatchesRegularExpression('/^FROM\s+\S+\s+AS\s+frankenphp_base$/m', $dockerfile);
        self::assertMatchesRegularExpression('/^FROM\s+frankenphp_base\s+AS\s+frankenphp_dev$/m', $dockerfile);
        self::assertDoesNotMatchRegularExpression('/^ENV\s+APP_ENV=prod\b/m', $dockerfile, 'test-host Dockerfile has no prod stage');

        preg_match_all('/^FROM\s+(\S+)/m', $dockerfile, $matches);
        self::assertNotEmpty($matches[1]);
        foreach ($matches[1] as $base) {
            if (str_starts_with($base, 'frankenphp_')) {
                continue;
            }
            self::assertMatchesRegularExpression('/@sha256:[0-9a-f]{64}$/', $base, "external base image {$base} must be digest-pinned");
        }
    }

    private static function withAppSecret(#[\SensitiveParameter] ?string $secret, \Closure $callback): void
    {
        $name = 'APP_SECRET';
        $previous = [
            'server' => array_key_exists($name, $_SERVER) ? $_SERVER[$name] : null,
            'server_exists' => array_key_exists($name, $_SERVER),
            'env' => array_key_exists($name, $_ENV) ? $_ENV[$name] : null,
            'env_exists' => array_key_exists($name, $_ENV),
            'process' => getenv($name),
        ];

        if (null === $secret) {
            unset($_SERVER[$name], $_ENV[$name]);
            putenv($name);
        } else {
            $_SERVER[$name] = $_ENV[$name] = $secret;
            putenv("{$name}={$secret}");
        }

        try {
            $callback();
        } finally {
            if ($previous['server_exists']) {
                $_SERVER[$name] = $previous['server'];
            } else {
                unset($_SERVER[$name]);
            }
            if ($previous['env_exists']) {
                $_ENV[$name] = $previous['env'];
            } else {
                unset($_ENV[$name]);
            }
            false === $previous['process'] ? putenv($name) : putenv("{$name}={$previous['process']}");
        }
    }
}
