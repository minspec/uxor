<?php

declare(strict_types=1);

namespace UXor\Website\Context;

use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Filesystem\Path;
use Symfony\Component\Process\Process;

final readonly class ReleaseSource
{
    public function __construct(private string $repository)
    {
    }

    /** Read regular Git blobs directly. Archives omit guides and checkouts can transform bytes. */
    public function extract(string $ref, string $commit, string $directory): void
    {
        if (!preg_match('/^[0-9]+\.[0-9]+\.[0-9]+$/D', $ref) || !preg_match('/^[0-9a-f]{40}$/D', $commit)) {
            throw new \InvalidArgumentException('Expected a release version X.Y.Z and a full lowercase Git commit ID.');
        }
        $git = fn (string ...$args): Process => new Process(['git', '--no-replace-objects', ...$args], $this->repository);
        $resolved = $git('rev-parse', '--verify', 'refs/tags/'.$ref.'^{commit}')->mustRun()->getOutput();
        if (trim($resolved) !== $commit) {
            throw new \RuntimeException('The release tag does not match the expected commit.');
        }

        $blobs = [];
        $tree = $git('ls-tree', '-rz', $commit)->mustRun()->getOutput();
        foreach (explode("\0", $tree) as $entry) {
            if (!str_starts_with($entry, '100')) {
                continue; // Skip symlinks, submodules and the trailing empty record.
            }
            [$metadata, $path] = explode("\t", $entry, 2);
            if (Path::isAbsolute($path) || Path::canonicalize($path) !== $path || '..' === $path || str_starts_with($path, '../')) {
                throw new \RuntimeException('Unsafe path in the release tree.');
            }
            $blobs[$path] = explode(' ', $metadata)[2];
        }

        if (!mkdir($directory, 0700)) {
            throw new \RuntimeException('Cannot create the release staging directory.');
        }
        $fs = new Filesystem();
        $batch = $git('cat-file', '--batch')->setInput(implode("\n", $blobs)."\n")->mustRun()->getOutput();
        $offset = 0;
        foreach ($blobs as $path => $oid) {
            // Each response is "<object> blob <size> LF", exactly <size> bytes, then LF.
            $end = strpos($batch, "\n", $offset);
            $header = false === $end ? [] : explode(' ', substr($batch, $offset, $end - $offset));
            if (3 !== \count($header) || $oid !== $header[0] || 'blob' !== $header[1] || !ctype_digit($header[2])) {
                throw new \RuntimeException('Cannot read release blob for '.$path);
            }
            $size = (int) $header[2];
            if ("\n" !== ($batch[$end + 1 + $size] ?? null)) {
                throw new \RuntimeException('Incomplete release blob for '.$path);
            }
            $fs->dumpFile($directory.'/'.$path, substr($batch, $end + 1, $size));
            $offset = $end + 1 + $size + 1;
        }
    }
}
