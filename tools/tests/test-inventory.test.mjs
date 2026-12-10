// Tests for tools/test-inventory.mjs: proves Turbo/dialog matrix column lookup reads the header row
// rather than hardcoded cell offsets (so a Stream replace/update entry cannot mask missing Back,
// Permanent, and Frame, advance coverage), fails closed when required columns are missing, and
// validates the real repository inventory.
// Run: node --test tools/tests/*.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { checkTurboDialogMatrixRows, validateTestInventory } from '../test-inventory.mjs';

const STANDARD_HEADER = '| Recipe | Back | Back, slow | Forward | N visits | Permanent | Frame reload | Frame, advance | Stream replace/update | Live re-render |';
const SEPARATOR = '|---|---|---|---|---|---|---|---|---|---|';
const TURBO_CONTROLLERS = new Map([
    ['widget', "import { isCachedCopy } from '../lib/uxor-turbo.js';\ndocument.addEventListener('turbo:before-cache', () => {});"],
]);

test('rejects a Turbo/dialog recipe lacking Back, Permanent, and Frame, advance even when Stream replace/update is filled', () => {
    const matrix = [
        STANDARD_HEADER,
        SEPARATOR,
        '| widget | · | · | · | · | · | · | · | lab.stream | · |',
    ].join('\n');
    const errors = checkTurboDialogMatrixRows(matrix, TURBO_CONTROLLERS);
    assert.equal(errors.length, 1);
    assert.match(errors[0], /widget.*cannot mark Back, Permanent, and Frame, advance all as "·"/);
});

test('accepts a Turbo/dialog recipe when Permanent (column index 4) is covered', () => {
    const matrix = [
        STANDARD_HEADER,
        SEPARATOR,
        '| widget | · | · | · | · | lab.permanent | · | · | · | · |',
    ].join('\n');
    assert.deepEqual(checkTurboDialogMatrixRows(matrix, TURBO_CONTROLLERS), []);
});

test('derives column indices from the header row even when matrix columns are reordered', () => {
    const reordered = [
        '| Recipe | Stream replace/update | Frame, advance | Permanent | Back |',
        '|---|---|---|---|---|',
        '| widget | lab.stream | · | · | · |',
    ].join('\n');
    const failErrors = checkTurboDialogMatrixRows(reordered, TURBO_CONTROLLERS);
    assert.equal(failErrors.length, 1);
    assert.match(failErrors[0], /widget/);

    const passReordered = [
        '| Recipe | Stream replace/update | Frame, advance | Permanent | Back |',
        '|---|---|---|---|---|',
        '| widget | · | · | lab.permanent | · |',
    ].join('\n');
    assert.deepEqual(checkTurboDialogMatrixRows(passReordered, TURBO_CONTROLLERS), []);
});

test('fails closed when a required Turbo coverage column is missing from the matrix header', () => {
    const missingPermanent = [
        '| Recipe | Back | Frame, advance | Stream replace/update |',
        '|---|---|---|---|',
        '| widget | lab.back | · | · |',
    ].join('\n');
    const errors = checkTurboDialogMatrixRows(missingPermanent, TURBO_CONTROLLERS);
    assert.equal(errors.length, 1);
    assert.match(errors[0], /missing required column "Permanent"/);
});

test('the real repository test inventory passes all checks', () => {
    const { errors } = validateTestInventory(fileURLToPath(new URL('../..', import.meta.url)));
    assert.deepEqual(errors, []);
});
