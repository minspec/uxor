import { expect } from '@playwright/test';

// Mate can wrap the public UXor operation in JSON-encoded transport text.
function catalog(value) {
    if (typeof value === 'string' && /^[{[]/.test(value.trimStart())) {
        try {
            return catalog(JSON.parse(value));
        } catch (error) {
            if (!(error instanceof SyntaxError)) throw error;
        }
    }
    if (value && typeof value === 'object') {
        if (value.operation === 'catalog') return value;
        for (const child of Object.values(value)) {
            const result = catalog(child);
            if (result) return result;
        }
    }
}

export async function findKbd(compose) {
    const output = await compose('exec', '-T', 'php', 'vendor/bin/mate', 'tools:call', 'uxor_catalog',
        '--query=kbd', '--format=json');
    const result = catalog(JSON.parse(output));
    expect(result?.data?.items, 'Mate returns Kbd as a catalog result').toEqual(
        expect.arrayContaining([expect.objectContaining({ name: 'kbd' })]),
    );
}
