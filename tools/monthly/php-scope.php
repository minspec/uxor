#!/usr/bin/env php
<?php

/*
 * The scope of the monthly job's PHP coverage and mutation testing (docs/TESTING.md, *Monthly job*): the recipes'
 * own src/ directories, which the test host's autoloader maps App\UXor\… to (test-host/composer.json), so what the test host's
 * PHPUnit tests run is the recipes' code. The test host's own code, its gitignored copies of the recipes
 * (test-host/src/UXor/) and the tests' fixtures are left out. Verifies that test-host/composer.json PSR-4 autoload
 * mappings cover every recipe src/ directory and its PHP files so new recipes cannot silently run against copied files.
 *
 * Writes, into <out dir>:
 * - phpunit.xml: test-host/phpunit.dist.xml with absolute paths and its <source> replaced by the recipes' src/, so a
 *   coverage report covers exactly them (`bin/phpunit --configuration <out dir>/phpunit.xml` from test-host/);
 * - infection.json5: Infection on the same directories, with that configuration, logs in <out dir>/infection/.
 *
 * Usage: php tools/monthly/php-scope.php [--timeout=<seconds per mutant>] [--root=<repo root>] <out dir>
 */

$options = getopt('', ['timeout:', 'root:'], $rest);
$out = $argv[$rest] ?? null;
if (null === $out) {
    fwrite(STDERR, "Usage: php tools/monthly/php-scope.php [--timeout=<seconds per mutant>] [--root=<repo root>] <out dir>\n");
    exit(64);
}

$root = isset($options['root']) ? realpath((string) $options['root']) : dirname(__DIR__, 2);
if (false === $root || !is_dir($root)) {
    fail(sprintf('repository root "%s" does not exist', (string) ($options['root'] ?? '')));
}
$testHost = $root.'/test-host';
if (!is_dir($out) && !mkdir($out, 0777, true) && !is_dir($out)) {
    fail(sprintf('cannot create "%s"', $out));
}
$out = realpath($out);

$sources = [];
foreach (glob($root.'/*/manifest.json') ?: [] as $manifest) {
    $recipe = dirname($manifest);
    if (is_dir($recipe.'/src')) {
        $sources[] = realpath($recipe.'/src') ?: $recipe.'/src';
    }
}
sort($sources, SORT_STRING);
if ([] === $sources) {
    fail('no recipe has a src/ directory');
}

verifyPsr4Alignment($root, $testHost, $sources);

$document = new DOMDocument();
$document->preserveWhiteSpace = false;
$document->formatOutput = true;
if (!$document->load($testHost.'/phpunit.dist.xml')) {
    fail('cannot read test-host/phpunit.dist.xml');
}
$phpunit = $document->documentElement;
$phpunit->setAttribute('bootstrap', $testHost.'/'.$phpunit->getAttribute('bootstrap'));
$phpunit->setAttribute('cacheDirectory', $out.'/phpunit-cache');
// the schema location is relative to the file, and Infection accepts only a relative one: none is needed here
$phpunit->removeAttributeNS('http://www.w3.org/2001/XMLSchema-instance', 'noNamespaceSchemaLocation');
foreach ($document->getElementsByTagName('testsuite') as $suite) {
    foreach ($suite->getElementsByTagName('directory') as $directory) {
        $directory->nodeValue = $testHost.'/'.$directory->nodeValue;
    }
}
$source = $document->getElementsByTagName('source')->item(0) ?? fail('test-host/phpunit.dist.xml has no <source>');
foreach (['include', 'exclude'] as $name) {
    while ($node = $source->getElementsByTagName($name)->item(0)) {
        $source->removeChild($node);
    }
}
$include = $document->createElement('include');
foreach ($sources as $directory) {
    $include->appendChild($document->createElement('directory', $directory))->setAttribute('suffix', '.php');
}
$source->insertBefore($include, $source->firstChild);
$document->save($out.'/phpunit.xml') ?: fail('cannot write phpunit.xml');

$timeout = (int) ($options['timeout'] ?? 30);
$infection = [
    'source' => ['directories' => $sources],
    'phpUnit' => ['configDir' => $out, 'customPath' => $testHost.'/vendor/phpunit/phpunit/phpunit'],
    'tmpDir' => $out.'/infection/tmp',
    'timeout' => $timeout,
    'logs' => [
        'text' => $out.'/infection/infection.log',
        'summary' => $out.'/infection/summary.log',
        'json' => $out.'/infection/infection.json',
        'html' => $out.'/infection/infection.html',
    ],
    'mutators' => ['@default' => true],
];
file_put_contents($out.'/infection.json5', json_encode($infection, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES)."\n") ?: fail('cannot write infection.json5');

fwrite(STDOUT, sprintf("Scope: %s\nWrote %s/phpunit.xml and %s/infection.json5\n", implode(', ', array_map(static fn (string $d): string => substr($d, strlen($root) + 1), $sources)), $out, $out));

/**
 * Ensures test-host/composer.json maps every recipe's src/ (and every PHP file under it) via PSR-4, and that no
 * declared PSR-4 path points to a missing directory.
 *
 * @param list<string> $sources
 */
function verifyPsr4Alignment(string $root, string $testHost, array $sources): void
{
    $composerFile = $testHost.'/composer.json';
    if (!is_file($composerFile)) {
        fail('cannot read test-host/composer.json');
    }
    try {
        $composer = json_decode((string) file_get_contents($composerFile), true, flags: JSON_THROW_ON_ERROR);
    } catch (JsonException $e) {
        fail(sprintf('invalid test-host/composer.json (%s)', $e->getMessage()));
    }
    $psr4 = $composer['autoload']['psr-4'] ?? null;
    if (!is_array($psr4)) {
        fail('test-host/composer.json has no autoload.psr-4 mapping');
    }

    $mappedDirs = [];
    foreach ($psr4 as $prefix => $paths) {
        foreach ((array) $paths as $relativePath) {
            if (!is_string($relativePath) || '' === $relativePath) {
                fail(sprintf('test-host/composer.json autoload.psr-4["%s"] has an invalid path', (string) $prefix));
            }
            $resolved = realpath($testHost.'/'.$relativePath);
            if (false === $resolved || !is_dir($resolved)) {
                fail(sprintf('test-host/composer.json autoload.psr-4["%s"] points to missing directory "%s"', (string) $prefix, $relativePath));
            }
            $mappedDirs[] = $resolved;
        }
    }

    $contains = static fn (string $parent, string $child): bool => $child === $parent || str_starts_with($child, $parent.DIRECTORY_SEPARATOR);

    $unmapped = [];
    foreach ($sources as $srcDir) {
        $relativeSrc = substr($srcDir, strlen($root) + 1);
        $coversSrc = false;
        foreach ($mappedDirs as $mappedDir) {
            if ($contains($srcDir, $mappedDir) || $contains($mappedDir, $srcDir)) {
                $coversSrc = true;
                break;
            }
        }
        if (!$coversSrc) {
            $unmapped[] = $relativeSrc;
            continue;
        }
        $iterator = new RecursiveIteratorIterator(new RecursiveDirectoryIterator($srcDir, FilesystemIterator::SKIP_DOTS));
        foreach ($iterator as $file) {
            if (!$file->isFile() || 'php' !== $file->getExtension()) {
                continue;
            }
            $fileDir = realpath($file->getPath()) ?: $file->getPath();
            $covered = false;
            foreach ($mappedDirs as $mappedDir) {
                if ($contains($mappedDir, $fileDir)) {
                    $covered = true;
                    break;
                }
            }
            if (!$covered) {
                $unmapped[] = substr($file->getPathname(), strlen($root) + 1);
            }
        }
    }

    if ([] !== $unmapped) {
        fail(sprintf(
            'test-host/composer.json autoload.psr-4 does not cover: %s (add PSR-4 mappings pointing at the recipes\' src/)',
            implode(', ', $unmapped),
        ));
    }
}

function fail(string $message): never
{
    fwrite(STDERR, 'php-scope: '.$message."\n");
    exit(1);
}
