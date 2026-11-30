import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { findDisallowedMentions } from '../check-github-mentions.mjs';

// The at-sign is built here, never written next to a name: this file must not itself hold a reference.
const AT = String.fromCharCode(0x40);

test('rejects an undeclared account mention with its location', () => {
    assert.deepEqual(findDisallowedMentions(`ship\nnotify ${AT}Release now`), [
        { token: `${AT}Release`, offset: 12, line: 2, column: 8 },
    ]);
});

test('compares allowlisted accounts case-insensitively', () => {
    assert.deepEqual(findDisallowedMentions(`thanks ${AT}XorMania`, ['xormania']), []);
});

test('rejects org and team mentions as one token', () => {
    assert.deepEqual(findDisallowedMentions(`ask ${AT}Example/release-team`), [
        { token: `${AT}Example/release-team`, offset: 4, line: 1, column: 5 },
    ]);
});

test('does not treat e-mail-like or embedded text as a mention', () => {
    assert.deepEqual(findDisallowedMentions(`dev${AT}example.com smoke-dark${AT}release package${AT}scope/name`), []);
});

test('remains strict inside Markdown code spans and fences', () => {
    const findings = findDisallowedMentions(`\`${AT}release\`\n\`\`\`text\n${AT}other\n\`\`\``);
    assert.deepEqual(
        findings.map(({ token }) => token),
        [`${AT}release`, `${AT}other`],
    );
});

test('rejects names that do not exist without making a network lookup', () => {
    assert.equal(findDisallowedMentions(`notify ${AT}unlikely-name-847291`).length, 1);
});

test('rejects a scoped package name and a bot command written as prose', () => {
    assert.deepEqual(
        findDisallowedMentions(`bump ${AT}playwright/test, then ${AT}codex review`).map(({ token }) => token),
        [`${AT}playwright/test`, `${AT}codex`],
    );
});

test('the commit-msg hook, self-contained, finds what the tool finds', () => {
    const hook = fileURLToPath(new URL('../hooks/commit-msg', import.meta.url));
    assert.doesNotMatch(fs.readFileSync(hook, 'utf8'), /check-github-mentions\.mjs"|\$root\/tools|import\(/);
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'commit-msg-'));
    const cases = [
        `fix: clean\n\n# On branch dev\n#\tmodified: a.md\n`,
        `#1 notify ${AT}release\n`,
        `fix: clean\n# ${AT}other in a comment\n`,
        `ask ${AT}Example/release-team, mail dev${AT}example.com, smoke-dark${AT}release\n`,
        `\`${AT}release\` in a span\n`,
        `fix: clean\n# ------------------------ >8 ------------------------\n+ ${AT}other in the diff\n`,
    ];
    for (const [index, message] of cases.entries()) {
        const file = path.join(dir, `m${index}`);
        fs.writeFileSync(file, message);
        const run = spawnSync('sh', [hook, file], { encoding: 'utf8' });
        const expected = findDisallowedMentions(message.split(/^# -{24} >8 -{24}$/m)[0]).map(({ token }) => token);
        const reported = [...run.stderr.matchAll(/disallowed GitHub mention (\S+)/g)].map((match) => match[1]);
        assert.deepEqual(reported, expected, message);
        assert.equal(run.status, expected.length ? 1 : 0, message);
    }
    fs.rmSync(dir, { recursive: true });
});

// The attribution rule (AGENTS.md, *UXor publication*): a trailer or a footer that credits an AI assistant or a tool
// with the work is refused, in a commit message and in a pull request's title and description. Prose that names a
// product or its files is not attribution and passes. The mention rule is unchanged and applies to every commit.
const tool = fileURLToPath(new URL('../check-github-mentions.mjs', import.meta.url));
const hook = fileURLToPath(new URL('../hooks/commit-msg', import.meta.url));

const CREDIT_TRAILERS = [
    'Co-Authored-By: Claude <noreply@anthropic.com>',
    'Co-authored-by: Copilot <175728472+Copilot@users.noreply.github.com>',
    'co-authored-by: ChatGPT <noreply@openai.com>',
    'Co-authored-by: Codex <codex@openai.com>',
    'Co-authored-by: Gemini <gemini@google.com>',
    'Co-authored-by: Cursor Agent <cursoragent@cursor.com>',
    'Assisted-by: Claude Code',
    'Generated-by: GitHub Copilot',
    // By its address alone: a vendor's no-reply or agent address, a bot's GitHub no-reply address
    'Co-Authored-By: Assistant <noreply@anthropic.com>',
    'Co-authored-by: Helper <noreply@openai.com>',
    'Co-Authored-By: Claude Quill 9.9 <noreply@anthropic.com>',
    'Co-authored-by: Review Helper <209825114+claude[bot]@users.noreply.github.com>',
    'Co-authored-by: codex[bot] <123456789+codex[bot]@users.noreply.github.com>',
    // By its name alone: a product, then Code, Agent, CLI or bot
    'Co-authored-by: Claude Code <claude-code@example.org>',
    'Co-authored-by: Cursor Agent <agent@example.org>',
    'Co-authored-by: Gemini CLI <gemini-cli@example.org>',
    'Co-authored-by: Codex bot <codex-bot@example.org>',
];
// People, whose name or address holds a product's word, a person's own GitHub no-reply address, a person at a vendor:
// their credit is welcome (AGENTS.md, *UXor publication*)
const PEOPLE = [
    'Co-authored-by: Claude Dupont <claude.dupont@example.org>',
    'Co-authored-by: Jean-Claude Martin <jean-claude.martin@example.org>',
    'Co-authored-by: Devin Lee <devin.lee@example.org>',
    'Signed-off-by: Aider Khan <aider.khan@example.org>',
    'Co-authored-by: Dana Reyes <dana@gemini.example.org>',
    'Co-authored-by: Claude Dupont <4242+claude-dupont@users.noreply.github.com>',
    'Co-authored-by: Jane Roe <jane.roe@anthropic.com>',
];
const CREDIT_FOOTERS = [
    '\u{1F916} Generated with [Claude Code](https://claude.com/claude-code)',
    'Generated with ChatGPT',
    'Generated by GitHub Copilot',
    '_Generated with Cursor_',
    // The shape a harness writes, on one line and broken across two (the link replaced by a placeholder)
    '_Generated by [Claude Code](https://example.org/placeholder)_',
    '_Generated by [Claude\nCode](https://example.org/placeholder)_',
    // The whole name credited is a product: alone, with a qualifier, with its vendor, or with a version
    'Generated by Claude Code',
    'Generated by OpenAI Codex',
    'Generated with Gemini Quill 9.9',
];
// aider's own trailer form, with an invented model and no version in it: refused by its no-reply address
const AIDER = 'Co-authored-by: aider (quill) <noreply@aider.chat>';
// Footers that credit people, whose names hold a product's word: the whole name credited is a person's
const PERSON_FOOTERS = [
    'Written by Claude Dupont',
    'Created by Devin Lee',
    'Built by Claude Dupont, tested by Dana Reyes',
];
// Each credit sits on line 5, after a subject, a blank line, a body and a blank line.
const credited = (line) => `fix(tools): keep the summary short\n\nThe body explains why.\n\n${line}\n`;
const NOT_CREDIT = [
    'chore(agents): keep hooks out of .claude/settings.json and .codex/hooks.json\n\n'
        + 'Neither .claude/settings.json nor .codex/hooks.json is tracked, and .codex/config.toml holds no hooks table.\n',
    'docs(agents): say how Claude Code and Codex read AGENTS.md\n\n'
        + 'Codex reads AGENTS.md directly; Claude Code reads it while no CLAUDE.md shadows it.\n',
    'docs: credit the pairing\n\nCo-authored-by: A Person <a.person@example.com>\n'
        + 'Signed-off-by: Another Person <another.person@example.com>\n',
    'docs(tools): refresh the packaged references\n\nThe copies are generated with composer docs:generate.\n',
];
const escaped = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

function scratch(t, prefix) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
    return dir;
}

function messages(dir, texts) {
    return texts.map((text, index) => {
        const file = path.join(dir, `m${index}`);
        fs.writeFileSync(file, text);
        return file;
    });
}

test('refuses a trailer or a footer that credits an AI assistant or a tool, at its line', (t) => {
    const files = messages(scratch(t, 'attribution-'), [...CREDIT_TRAILERS, ...CREDIT_FOOTERS].map(credited));
    const run = spawnSync(process.execPath, [tool, ...files], { encoding: 'utf8' });
    assert.equal(run.status, 1, run.stderr);
    for (const [index, file] of files.entries()) {
        assert.match(run.stderr, new RegExp(`^${escaped(file)}:5:\\d+: .*attribution`, 'mi'),
            [...CREDIT_TRAILERS, ...CREDIT_FOOTERS][index]);
    }
});

test('refuses attribution in a pull request description and title read from standard input', () => {
    const description = `## Summary\n\nKeeps hooks out of .claude/settings.json.\n\n${CREDIT_FOOTERS[0]}\n`;
    const body = spawnSync(process.execPath, [tool, '--surface', 'pull-request-description'], { input: description, encoding: 'utf8' });
    assert.equal(body.status, 1, body.stderr);
    assert.match(body.stderr, /^<stdin>:5:\d+: .*attribution/mi);
    const title = spawnSync(process.execPath, [tool, '--surface', 'pull-request-title'], { input: `${CREDIT_FOOTERS[1]}\n`, encoding: 'utf8' });
    assert.equal(title.status, 1, title.stderr);
    assert.match(title.stderr, /^<stdin>:1:\d+: .*attribution/mi);
});

test('passes prose that names a product or its files, and a human co-author', (t) => {
    const files = messages(scratch(t, 'attribution-'), NOT_CREDIT);
    const run = spawnSync(process.execPath, [tool, ...files], { encoding: 'utf8' });
    assert.equal(run.status, 0, run.stderr);
    const title = 'chore(agents): keep hooks out of .claude/settings.json and .codex/hooks.json\n';
    const titled = spawnSync(process.execPath, [tool, '--surface', 'pull-request-title'], { input: title, encoding: 'utf8' });
    assert.equal(titled.status, 0, titled.stderr);
});

test('passes a person credited in a trailer, whatever product words their name or address holds', (t) => {
    const files = messages(scratch(t, 'attribution-'), PEOPLE.map(credited));
    const run = spawnSync(process.execPath, [tool, ...files], { encoding: 'utf8' });
    assert.equal(run.status, 0, run.stderr);
    assert.equal(run.stderr, '');
});

test("refuses aider's own trailer by its no-reply address, in the tool and the hook", (t) => {
    const [file] = messages(scratch(t, 'attribution-'), [credited(AIDER)]);
    const run = spawnSync(process.execPath, [tool, file], { encoding: 'utf8' });
    assert.equal(run.status, 1, run.stderr);
    assert.match(run.stderr, /:5:\d+: .*attribution/i);
    const hooked = spawnSync('sh', [hook, file], { encoding: 'utf8' });
    assert.equal(hooked.status, 1, hooked.stderr);
    assert.match(hooked.stderr, /^commit message:5:\d+: .*attribution/mi);
});

test('passes a footer that credits a person, whatever product words their name holds', (t) => {
    const files = messages(scratch(t, 'attribution-'), PERSON_FOOTERS.map(credited));
    const run = spawnSync(process.execPath, [tool, ...files], { encoding: 'utf8' });
    assert.equal(run.status, 0, run.stderr);
    assert.equal(run.stderr, '');
});

test('the commit-msg hook passes a footer that credits a person, whatever product words their name holds', (t) => {
    for (const [index, file] of messages(scratch(t, 'commit-msg-'), PERSON_FOOTERS.map(credited)).entries()) {
        const run = spawnSync('sh', [hook, file], { encoding: 'utf8' });
        assert.equal(run.status, 0, `${PERSON_FOOTERS[index]}\n${run.stderr}`);
    }
});

// The owner's four agent clients, each by product name in a trailer (at a person's address, so the name is what refuses
// it) and in a "Generated with" footer. Two of them write no credit by default: a credit a person or an agent adds is
// refused all the same. A person named with one of their words passes.
const OTHER_CLIENT_CREDITS = ['Claude', 'Codex', 'Grok', 'Antigravity'].flatMap((product) => [
    `Co-authored-by: ${product} <${product.toLowerCase()}@example.org>`,
    `Generated with ${product}`,
]);
const OTHER_CLIENT_PEOPLE = [
    'Co-authored-by: Grok Hansen <grok.hansen@example.org>',
    'Written by Grok Hansen',
    'Co-authored-by: Dana Reyes <dana@antigravity.example.org>',
];

test('refuses a credit naming each of the four agent clients, and passes a person named with their words', (t) => {
    const dir = scratch(t, 'other-clients-');
    const refused = messages(dir, OTHER_CLIENT_CREDITS.map(credited));
    const run = spawnSync(process.execPath, [tool, ...refused], { encoding: 'utf8' });
    assert.equal(run.status, 1, run.stderr);
    for (const [index, file] of refused.entries()) {
        assert.match(run.stderr, new RegExp(`^${escaped(file)}:5:\\d+: .*attribution`, 'mi'), OTHER_CLIENT_CREDITS[index]);
    }
    const people = spawnSync(process.execPath, [tool, ...OTHER_CLIENT_PEOPLE.map((line, index) => {
        const file = path.join(dir, `person${index}`);
        fs.writeFileSync(file, credited(line));
        return file;
    })], { encoding: 'utf8' });
    assert.equal(people.status, 0, people.stderr);
});

test('the commit-msg hook refuses a credit naming each of the four agent clients, and passes a person named with their words', (t) => {
    const dir = scratch(t, 'other-clients-');
    for (const [index, file] of messages(dir, OTHER_CLIENT_CREDITS.map(credited)).entries()) {
        const run = spawnSync('sh', [hook, file], { encoding: 'utf8' });
        assert.equal(run.status, 1, OTHER_CLIENT_CREDITS[index]);
        assert.match(run.stderr, /^commit message:5:\d+: .*attribution/mi, OTHER_CLIENT_CREDITS[index]);
    }
    for (const line of OTHER_CLIENT_PEOPLE) {
        const file = path.join(dir, 'person');
        fs.writeFileSync(file, credited(line));
        const run = spawnSync('sh', [hook, file], { encoding: 'utf8' });
        assert.equal(run.status, 0, `${line}\n${run.stderr}`);
    }
});

// A footer is read in a message's last paragraph only: body prose that happens to begin with "made with" and a
// product's word passes, and a footer in the last paragraph is refused, before git's comment template too.
const BODY_PROSE = 'fix(table): keep the resize handle visible\n\nThe column handle keeps its pointer while dragging, because it is\n'
    + 'made with cursor: col-resize in the table stylesheet.\n\nSigned-off-by: A Person <a.person@example.com>\n';
const LAST_FOOTER = 'fix(table): keep the resize handle visible\n\nThe column handle keeps its pointer while dragging, because it is\n'
    + 'made with cursor: col-resize in the table stylesheet.\n\nGenerated with ChatGPT\n';
const TEMPLATE = '\n# Please enter the commit message for your changes. Lines starting\n# with \'#\' will be ignored.\n#\n# On branch dev\n';

test('reads a footer in the last paragraph only: body prose beginning "made with cursor" passes, a last-paragraph footer is refused', (t) => {
    const [prose, footer] = messages(scratch(t, 'paragraphs-'), [BODY_PROSE, LAST_FOOTER]);
    const run = spawnSync(process.execPath, [tool, prose], { encoding: 'utf8' });
    assert.equal(run.status, 0, run.stderr);
    const refused = spawnSync(process.execPath, [tool, footer], { encoding: 'utf8' });
    assert.equal(refused.status, 1, refused.stderr);
    assert.match(refused.stderr, /:6:\d+: [^\n]*attribution/i);
});

test('the commit-msg hook reads a footer in the last paragraph only, before git\'s comment template', (t) => {
    const [prose, footer, templated] = messages(scratch(t, 'paragraphs-'), [BODY_PROSE, LAST_FOOTER, `${LAST_FOOTER}${TEMPLATE}`]);
    const run = (file) => spawnSync('sh', [hook, file], { encoding: 'utf8' });
    assert.equal(run(prose).status, 0, run(prose).stderr);
    for (const [file, name] of [[footer, 'a last-paragraph footer'], [templated, 'a last-paragraph footer before the comment template']]) {
        const ran = run(file);
        assert.equal(ran.status, 1, `${name}: ${ran.stderr}`);
        assert.match(ran.stderr, /^commit message:6:\d+: [^\n]*attribution/mi, name);
    }
});

// A trailer block may end the message: then the footer is read in the paragraph before it as well. A footer is the
// first line with letters in its paragraph, so a rule line such as "---" above it is skipped, and body prose whose
// continuation line begins with a credit phrase passes. Paragraphs are split on blank lines with either line ending.
const FOOTER_LINE = 'Generated with [Cursor](https://example.org/placeholder)';
const BEFORE_TRAILERS = [
    ['a footer, then a co-author trailer', `fix(tools): keep the summary short\n\nThe body explains why.\n\n${FOOTER_LINE}\n\nCo-authored-by: Jane Roe <jane@example.com>\n`, 5],
    ['a footer, then a sign-off', `fix(tools): keep the summary short\n\nThe body explains why.\n\n${FOOTER_LINE}\n\nSigned-off-by: Jane Roe <jane@example.com>\n`, 5],
    ['a rule line and a footer, then a trailer block', `fix(tools): keep the summary short\n\nThe body explains why.\n\n---\n_${FOOTER_LINE}_\n\nCo-authored-by: Jane Roe <jane@example.com>\nSigned-off-by: Jane Roe <jane@example.com>\n`, 6],
    ['a rule line and a footer, last', `fix(tools): keep the summary short\n\nThe body explains why.\n\n---\n_${FOOTER_LINE}_\n`, 6],
    ['a footer, then a co-author trailer, with CRLF', `fix(tools): keep the summary short\n\nThe body explains why.\n\n${FOOTER_LINE}\n\nCo-authored-by: Jane Roe <jane@example.com>\n`.replaceAll('\n', '\r\n'), 5],
    ['a footer last, with CRLF', LAST_FOOTER.replaceAll('\n', '\r\n'), 6],
];
const PROSE_BEFORE_TRAILERS = [
    ['body prose, then a trailer block', BODY_PROSE.replace('Signed-off-by: A Person <a.person@example.com>\n', 'Co-authored-by: Jane Roe <jane@example.com>\nSigned-off-by: A Person <a.person@example.com>\n')],
    ['body prose, then a sign-off, with CRLF', BODY_PROSE.replaceAll('\n', '\r\n')],
    ['body prose as the last paragraph, no trailer', BODY_PROSE.replace('\n\nSigned-off-by: A Person <a.person@example.com>\n', '\n')],
];

test('reads a footer before a closing trailer block too, after a rule line, with either line ending; body prose still passes', (t) => {
    const files = messages(scratch(t, 'paragraphs-'), BEFORE_TRAILERS.map(([, text]) => text));
    for (const [index, [name, , line]] of BEFORE_TRAILERS.entries()) {
        const run = spawnSync(process.execPath, [tool, files[index]], { encoding: 'utf8' });
        assert.equal(run.status, 1, `${name}: ${run.stderr}`);
        assert.match(run.stderr, new RegExp(`:${line}:\\d+: [^\\n]*attribution`, 'i'), name);
    }
    for (const [name, text] of PROSE_BEFORE_TRAILERS) {
        const run = spawnSync(process.execPath, [tool, '--surface', 'pull-request-description'], { input: text, encoding: 'utf8' });
        assert.equal(run.status, 0, `${name}: ${run.stderr}`);
    }
    const crlf = spawnSync(process.execPath, [tool, '--surface', 'pull-request-description'], { input: BEFORE_TRAILERS[5][1], encoding: 'utf8' });
    assert.equal(crlf.status, 1, `a description with CRLF and a footer last: ${crlf.stderr}`);
});

test('the commit-msg hook reads a footer before a closing trailer block too, after a rule line, with either line ending; body prose still passes', (t) => {
    const dir = scratch(t, 'paragraphs-');
    const files = messages(dir, [...BEFORE_TRAILERS.map(([, text]) => text), ...PROSE_BEFORE_TRAILERS.map(([, text]) => text)]);
    for (const [index, [name, , line]] of BEFORE_TRAILERS.entries()) {
        const run = spawnSync('sh', [hook, files[index]], { encoding: 'utf8' });
        assert.equal(run.status, 1, `${name}: ${run.stderr}`);
        assert.match(run.stderr, new RegExp(`^commit message:${line}:\\d+: [^\\n]*attribution`, 'mi'), name);
    }
    for (const [index, [name]] of PROSE_BEFORE_TRAILERS.entries()) {
        const run = spawnSync('sh', [hook, files[BEFORE_TRAILERS.length + index]], { encoding: 'utf8' });
        assert.equal(run.status, 0, `${name}: ${run.stderr}`);
    }
});

// Bots that are not AI assistants: a bot's GitHub no-reply address is refused only when the bot's name is a listed
// product, so a dependency or workflow bot and Dependabot's sign-off pass
const NOT_AI_BOTS = [
    'Co-authored-by: dependabot[bot] <49699333+dependabot[bot]@users.noreply.github.com>',
    'Co-authored-by: github-actions[bot] <41898282+github-actions[bot]@users.noreply.github.com>',
    'Signed-off-by: dependabot[bot] <support@github.com>',
];

// (A bot's no-reply address holds "]@users", which the mention rule reads as an account reference: that verdict is
// the mention rule's and stays. These cases pin that the attribution rule reports none of them.)
test('reports no AI attribution for a bot that is not an AI assistant, at its GitHub no-reply address or in Dependabot\'s sign-off', (t) => {
    const files = messages(scratch(t, 'bots-'), NOT_AI_BOTS.map(credited));
    const run = spawnSync(process.execPath, [tool, ...files], { encoding: 'utf8' });
    assert.doesNotMatch(run.stderr, /:\d+:\d+: [^\n]*attribution/i, run.stderr);
    const signOff = spawnSync(process.execPath, [tool, files[2]], { encoding: 'utf8' });
    assert.equal(signOff.status, 0, `Dependabot's sign-off passes: ${signOff.stderr}`);
});

test('the commit-msg hook reports no AI attribution for a bot that is not an AI assistant, at its GitHub no-reply address or in Dependabot\'s sign-off', (t) => {
    for (const [index, file] of messages(scratch(t, 'commit-msg-'), NOT_AI_BOTS.map(credited)).entries()) {
        const run = spawnSync('sh', [hook, file], { encoding: 'utf8' });
        assert.doesNotMatch(run.stderr, /:\d+:\d+: [^\n]*attribution/i, `${NOT_AI_BOTS[index]}\n${run.stderr}`);
        if (index === 2) {
            assert.equal(run.status, 0, `Dependabot's sign-off passes: ${run.stderr}`);
        }
    }
});

// The list of AI products and addresses is named, as the allow-list is: a named list that cannot be read fails the
// check, so the required check never switches itself off. Unnamed, the tool reads the list beside it; a copy of the
// tool alone has none and applies the mention rule only. The hook, on a branch without the list, says so on the
// terminal and applies the mention rule only: it never refuses a commit because the list is absent.
const LIST = '.github/ai-credits';

test('a named AI list that is missing or unreadable fails the check, naming the file', (t) => {
    const dir = scratch(t, 'attribution-list-');
    const [file] = messages(dir, ['docs: a clean message\n']);
    for (const list of [path.join(dir, 'no-such-list'), dir]) {
        const run = spawnSync(process.execPath, [tool, '--ai-credits-file', list, file], { encoding: 'utf8' });
        assert.notEqual(run.status, 0, `${list}: ${run.stderr}`);
        assert.ok(run.stderr.includes(list), `the message names ${list}: ${run.stderr}`);
    }
});

test('the named AI list refuses an AI credit and passes a person', (t) => {
    const named = (text) => spawnSync(process.execPath, [tool, '--ai-credits-file', LIST, ...messages(scratch(t, 'attribution-list-'), [text])],
        { cwd: fileURLToPath(new URL('../..', import.meta.url)), encoding: 'utf8' });
    const refused = named(credited(CREDIT_TRAILERS[8]));
    assert.equal(refused.status, 1, refused.stderr);
    assert.match(refused.stderr, /:5:\d+: .*attribution/i);
    const person = named(credited(PEOPLE[0]));
    assert.equal(person.status, 0, person.stderr);
});

test('a copy of the tool alone, with no list, applies the mention rule only', (t) => {
    const dir = scratch(t, 'attribution-alone-');
    const copy = path.join(dir, 'tools/check-github-mentions.mjs');
    fs.mkdirSync(path.dirname(copy));
    fs.copyFileSync(tool, copy);
    const [clean, mention, credit] = messages(dir, ['docs: a clean message\n', `docs: thank the reviewer\n\nThanks, ${AT}reviewer-name.\n`, credited(CREDIT_TRAILERS[0])]);
    const run = (file) => spawnSync(process.execPath, [copy, file], { cwd: dir, encoding: 'utf8' });
    assert.equal(run(clean).status, 0, 'a clean message passes');
    assert.equal(run(mention).status, 1, 'a mention is still refused');
    assert.equal(run(credit).status, 0, 'an AI credit is not checked without a list');
});

test('the commit-msg hook, on a branch without the AI list, notes it on the terminal and applies the mention rule only', (t) => {
    const repo = scratch(t, 'commit-msg-no-list-');
    const init = spawnSync('git', ['init', '--quiet'], { cwd: repo, encoding: 'utf8' });
    assert.equal(init.status, 0, init.stderr);
    const [clean, mention, credit] = messages(repo, ['docs: a clean message\n', `docs: thank the reviewer\n\nThanks, ${AT}reviewer-name.\n`, credited(CREDIT_TRAILERS[0])]);
    const run = (file) => spawnSync('sh', [hook, file], { cwd: repo, encoding: 'utf8' });
    for (const [file, status, name] of [[clean, 0, 'a clean message'], [credit, 0, 'an AI credit, with no list to read'], [mention, 1, 'a mention']]) {
        const ran = run(file);
        assert.equal(ran.status, status, `${name}: ${ran.stderr}`);
        assert.ok(ran.stderr.includes(LIST), `${name}: the note names ${LIST}: ${ran.stderr}`);
    }
});

test('the commit-msg hook refuses the same trailers and footers, at their line', (t) => {
    const credits = [...CREDIT_TRAILERS, ...CREDIT_FOOTERS];
    for (const [index, file] of messages(scratch(t, 'commit-msg-'), credits.map(credited)).entries()) {
        const run = spawnSync('sh', [hook, file], { encoding: 'utf8' });
        assert.equal(run.status, 1, credits[index]);
        assert.match(run.stderr, /^commit message:5:\d+: .*attribution/mi, credits[index]);
    }
});

test('the commit-msg hook passes prose that names a product or its files, a human co-author, and a credit in the diff', (t) => {
    const diff = `fix: clean\n# ------------------------ >8 ------------------------\n+${CREDIT_FOOTERS[0]}\n+${CREDIT_TRAILERS[0]}\n`;
    const texts = [...NOT_CREDIT, diff];
    for (const [index, file] of messages(scratch(t, 'commit-msg-'), texts).entries()) {
        const run = spawnSync('sh', [hook, file], { encoding: 'utf8' });
        assert.equal(run.status, 0, `${texts[index]}\n${run.stderr}`);
    }
});

test('the commit-msg hook passes a person credited in a trailer, whatever product words their name or address holds', (t) => {
    for (const [index, file] of messages(scratch(t, 'commit-msg-'), PEOPLE.map(credited)).entries()) {
        const run = spawnSync('sh', [hook, file], { encoding: 'utf8' });
        assert.equal(run.status, 0, `${PEOPLE[index]}\n${run.stderr}`);
    }
});

test('--commit checks attribution on a commit not yet on origin/dev or origin/main, and mentions on every commit', (t) => {
    const repo = scratch(t, 'attribution-commits-');
    const env = {
        ...Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith('GIT_'))),
        HOME: repo,
        GIT_CONFIG_NOSYSTEM: '1',
        GIT_CONFIG_GLOBAL: path.join(repo, 'no-global-config'),
        GIT_AUTHOR_NAME: 'A Person',
        GIT_AUTHOR_EMAIL: 'a.person@example.com',
        GIT_COMMITTER_NAME: 'A Person',
        GIT_COMMITTER_EMAIL: 'a.person@example.com',
    };
    const git = (...args) => {
        const run = spawnSync('git', ['-c', 'commit.gpgsign=false', ...args], { cwd: repo, env, encoding: 'utf8' });
        assert.equal(run.status, 0, run.stderr);
        return run.stdout.trim();
    };
    const commit = (message) => {
        git('commit', '--quiet', '--allow-empty', '--cleanup=verbatim', '--message', message);
        return git('rev-parse', 'HEAD');
    };
    git('init', '--quiet', '--initial-branch=dev');
    const onDev = commit(credited(CREDIT_TRAILERS[0]));
    const mentionOnDev = commit(`docs: thank the reviewer\n\nThanks, ${AT}reviewer-name.\n`);
    git('update-ref', 'refs/remotes/origin/dev', 'HEAD');
    git('checkout', '--quiet', '--orphan', 'main');
    const onMain = commit(credited(CREDIT_FOOTERS[0]));
    git('update-ref', 'refs/remotes/origin/main', 'HEAD');
    git('checkout', '--quiet', 'dev');
    const fresh = commit(credited(CREDIT_TRAILERS[1]));
    const freshFooter = commit(credited(CREDIT_FOOTERS[1]));
    const naming = commit(NOT_CREDIT[0]);

    const check = (sha) => spawnSync(process.execPath, [tool, '--commit', sha], { cwd: repo, env, encoding: 'utf8' });
    for (const [sha, name] of [[onDev, 'a commit on origin/dev'], [onMain, 'a commit on origin/main'], [naming, 'a new commit naming the files']]) {
        const run = check(sha);
        assert.equal(run.status, 0, `${name}: ${run.stderr}`);
    }
    for (const [sha, name] of [[fresh, 'a new commit with a trailer'], [freshFooter, 'a new commit with a footer']]) {
        const run = check(sha);
        assert.equal(run.status, 1, `${name}: ${run.stderr}`);
        assert.match(run.stderr, /:5:\d+: .*attribution/i, name);
    }
    const mentioned = check(mentionOnDev);
    assert.equal(mentioned.status, 1, `a mention on origin/dev: ${mentioned.stderr}`);
    assert.match(mentioned.stderr, /disallowed GitHub mention/);
});
