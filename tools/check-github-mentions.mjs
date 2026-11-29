#!/usr/bin/env node
// Fails when outbound GitHub text (a pull request's title or description, a commit message) holds a token GitHub can
// read as an account or team reference: an at-sign followed by a login, alone or as org/team, case-insensitive. Such
// a token notifies or links whoever holds that name, now or after they register it, so none is allowed unless it is
// named, for this repository, in .github/mention-allowlist (or with --allow). The check is offline and deny by
// default: it never asks GitHub whether a name exists, and it stays strict inside Markdown code spans and fences,
// which a later copy (a pull request description becoming a merge commit) need not keep. E-mail-like text and a token
// glued to a word (an address, a package path) are not references and pass. CONTRIBUTING.md, *Commits and pull
// requests*; .github/workflows/metadata.yml runs it on every pull request, tools/hooks/commit-msg before a commit.
//
// It also fails on AI attribution (AGENTS.md, *UXor publication*): a `<Word>-by:` trailer whose name or address is
// an AI assistant's or a tool's, or a "Generated with" footer crediting one, as the list names them (--ai-credits-file,
// or else .github/ai-credits beside this tool; a copy of the tool alone, with neither, applies the mention rule). Only
// those two forms are read, and a trailer is matched by its whole identity, so prose that names a product or its
// files passes, and so does a person whose name holds a product's word. With --commit, the message comes from the repository in the
// working directory, and the attribution rule applies only to a commit that neither origin/dev nor origin/main
// holds yet: older commits keep the text they were merged with. The mention rule applies to every commit.
//
// Usage: node tools/check-github-mentions.mjs [--allow NAME] [--allow-file FILE] [--ai-credits-file FILE] [--surface NAME] [--json] [--redact] [--commit REV ...] [file ...]
// Exit status 0 when nothing undeclared is found, 1 naming each finding, 2 on bad usage.
// Test: node --test tools/tests/*.test.mjs

import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';

const LOGIN = '[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?';
const MENTION = new RegExp(
  `(^|[^A-Za-z0-9_])@(${LOGIN})(?:\/(${LOGIN}))?(?![A-Za-z0-9-])`,
  'gm',
);

// The products, vendors, qualifiers and no-reply addresses of the AI assistants and tools a credit must not name
const CREDITS_FILE = fileURLToPath(new URL('../.github/ai-credits', import.meta.url));
// A trailer of the `<Word>-by:` family (Co-authored-by, Assisted-by, Generated-by), a line of its own
const CREDIT_TRAILER = /^[ \t]*([A-Za-z]+(?:-[A-Za-z]+)*-by)[ \t]*:[ \t]*(.*?)[ \t]*$/gim;

function normalize(value) {
  return value.replace(/^@/, '').toLowerCase();
}

function locationAt(text, offset) {
  const before = text.slice(0, offset);
  const lines = before.split('\n');
  return { line: lines.length, column: lines.at(-1).length + 1 };
}

export function findDisallowedMentions(text, allowed = []) {
  const allowlist = new Set([...allowed].map(normalize));
  const findings = [];

  MENTION.lastIndex = 0;
  for (const match of text.matchAll(MENTION)) {
    const prefix = match[1];
    const account = match[2];
    const team = match[3];
    const value = team ? `${account}/${team}` : account;
    const token = `@${value}`;
    const offset = match.index + prefix.length;

    if (!allowlist.has(normalize(value))) {
      findings.push({ token, offset, ...locationAt(text, offset) });
    }
  }

  return findings;
}

// The lists of an AI credits file. A named file must be there; the default one, beside this tool, may be absent, and
// then there are no lists and only the mention rule applies.
export function readCredits(filename = CREDITS_FILE, { required = filename !== CREDITS_FILE } = {}) {
    const credits = { product: [], vendor: [], qualifier: [], address: [] };
    if (!required && !fs.existsSync(filename)) return credits;
    let text;
    try {
        text = fs.readFileSync(filename, 'utf8');
    } catch (error) {
        throw new Error(`cannot read the AI credits file ${filename}: ${error.code ?? error.message}`);
    }
    for (const line of text.split(/\r?\n/)) {
        const entry = line.trim();
        if (!entry || entry.startsWith('#')) continue;
        const [kind, value, ...rest] = entry.split(/\s+/);
        if (!Object.hasOwn(credits, kind) || !value || rest.length) throw new Error(`${filename}: not an entry: ${entry}`);
        credits[kind].push(value.toLowerCase());
    }
    return credits;
}

const escape = (value) => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

const any = (values) => values.map(escape).join('|');

// One test for every credit, in a trailer or a footer: the whole name credited is a product, alone or with its
// vendor before it and a listed qualifier or any words holding a version after it (Claude Code, GitHub Copilot,
// Cursor Agent, a model's name and number). A person, a product's word and then a surname, holds no version.
function productName(credits) {
    const product = `(?:(?:${any(credits.vendor)})[ \\t]+)?(?:${any(credits.product)})`;
    return new RegExp(`^${product}(?:[ \\t-]+(?:${any(credits.qualifier)})|(?:[ \\t-]+\\S+)*?[ \\t-]+v?\\d\\S*(?:[ \\t-]+\\S+)*)?$`, 'i');
}

// A trailer's value, "Name <address>", a name or an address alone, credits a product by its whole name, by a listed
// no-reply or agent address, or by the GitHub noreply address of a bot named for a product. A person never matches.
function trailerCredit(value, credits, isProduct) {
    const parts = value.match(/^(.*?)[ \t]*<([^<>]*)>$/);
    const who = (parts ? parts[1] : value).trim().replace(/^["']|["']$/g, '').replace(/\[bot\]$/i, '');
    const address = (parts ? parts[2] : /^\S+@\S+$/.test(value) ? value : '').trim().toLowerCase();
    const bot = address.match(/^(?:\d+\+)?(.+)\[bot\]@users\.noreply\.github\.com$/);
    return Boolean((who && isProduct(who)) || credits.address.includes(address) || (bot && isProduct(bot[1])));
}

// A footer line saying how the work was produced, with an emoji or emphasis around it allowed. Read only where a
// footer stands (footerStarts): in the body, the same words are prose about a UI kit.
const CREDIT_FOOTER = /^[^\p{L}\p{N}\n]*((?:generated|created|made|written|built|assisted)[ \t]+(?:with|by|using)[ \t]+)(.*)/iu;

// The name a footer credits: a link's text (also when the link breaks onto the next line), or the words up to the
// next clause ("Built by A, tested by B"), without the emphasis around them
function footerName(rest) {
    const link = rest.match(/^[\s*_"']*\[([^\]]*)/);
    const words = (link ? link[1] : rest).split(/[,;:!?()]|\.(?:\s|$)|\s(?:and|by|for|from|in|on|via|with|using)\s/i)[0];
    return words.replace(/^[\s*_"'[]+|[\s*_"'\]]+$/g, '');
}

// A line of a trailer block (Key: value), or the continuation of one
const TRAILER_LINE = /^(?:[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*:[ \t]*\S|[ \t]+\S)/;

// Where a footer stands: the first line holding letters (so past a `---` rule) of the last paragraph, or of the one
// before it when the last is all trailers. A credit on a later line of a paragraph, such as wrapped prose, is not
// read: this is a net, not a complete detector. Paragraphs split on blank lines with either line ending, as a
// description edited on the web has CRLF.
function footerStarts(text, end = text.trimEnd().length) {
    const starts = [0, ...[...text.slice(0, end).matchAll(/\r?\n(?:[ \t]*\r?\n)+/g)].map((gap) => gap.index + gap[0].length)];
    const last = starts.at(-1);
    const trailers = text.slice(last, end).split(/\r?\n/).every((line) => TRAILER_LINE.test(line));
    const start = trailers && starts.length > 1 ? starts.at(-2) : last;
    const lettered = text.slice(start, end).match(/^(?:[^\p{L}\n]*\n)*/u)[0].length;
    return [start + lettered];
}

export function findAttribution(text, credits = readCredits()) {
    if (credits.product.length === 0) return [];
    const pattern = productName(credits);
    const isProduct = (name) => pattern.test(name.trim());
    const findings = [];
    for (const match of text.matchAll(CREDIT_TRAILER)) {
        if (!trailerCredit(match[2], credits, isProduct)) continue;
        const offset = match.index + match[0].indexOf(match[1]);
        findings.push({ kind: `${match[1]} trailer`, offset, ...locationAt(text, offset) });
    }
    for (const start of footerStarts(text)) {
        const match = text.slice(start).match(CREDIT_FOOTER);
        if (!match || !isProduct(footerName(match[2]))) continue;
        const offset = start + match.index + match[0].indexOf(match[1]);
        findings.push({ kind: 'footer', offset, ...locationAt(text, offset) });
    }
    return findings.sort((a, b) => a.offset - b.offset);
}

// Keep useful locations and the reason for rejection without republishing account references in CI diagnostics.
function redactDisallowedMentions(text, allowed) {
  return findDisallowedMentions(text, allowed).reduceRight(
    (output, { offset, token }) => `${output.slice(0, offset)}[redacted mention]${output.slice(offset + token.length)}`,
    text,
  );
}

function usage() {
  return `Usage: node tools/check-github-mentions.mjs [options] [file ...]

Reject undeclared GitHub mention-shaped tokens in outbound text. With no files,
read standard input.

Options:
  --allow NAME       Allow one account or org/team (repeatable)
  --allow-file FILE  Read allowed names, one per line (# comments permitted)
  --ai-credits-file FILE
                     Read the AI credits list (default: .github/ai-credits
                     beside this tool, if there)
  --surface NAME     Label findings with the destination surface
  --commit REV       Check that commit's message (repeatable); attribution only if
                     neither origin/dev nor origin/main holds it
  --json             Emit findings as JSON Lines
  --redact           Remove rejected account tokens from diagnostic output
  --help             Show this help
`;
}

function readAllowFile(filename) {
  return fs
    .readFileSync(filename, 'utf8')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith('#'));
}

function parseArguments(argv) {
  const options = {
    allowed: [],
    files: [],
    commits: [],
    surface: 'github-metadata',
    json: false,
    redact: false,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const argument = argv[index];
    if (argument === '--help') {
      options.help = true;
    } else if (argument === '--json') {
      options.json = true;
    } else if (argument === '--redact') {
      options.redact = true;
    } else if (['--allow', '--allow-file', '--ai-credits-file', '--surface', '--commit'].includes(argument)) {
      const value = argv[index + 1];
      if (!value) throw new Error(`${argument} requires a value`);
      index += 1;
      if (argument === '--allow') options.allowed.push(value);
      if (argument === '--allow-file') options.allowed.push(...readAllowFile(value));
      if (argument === '--surface') options.surface = value;
      if (argument === '--commit') options.commits.push(value);
      if (argument === '--ai-credits-file') options.creditsFile = value;
    } else if (argument.startsWith('-') && argument !== '-') {
      throw new Error(`unknown option: ${argument}`);
    } else {
      options.files.push(argument);
    }
  }

  return options;
}

function report(diagnostic, options) {
  const output = options.redact ? redactDisallowedMentions(diagnostic, options.allowed) : diagnostic;
  if (options.json) {
    process.stdout.write(output);
  } else {
    process.stderr.write(output);
  }
}

function checkInput(label, text, options, { attribution = true } = {}) {
  const findings = findDisallowedMentions(text, options.allowed);
  for (const finding of findings) {
    report(options.json
      ? `${JSON.stringify({ surface: options.surface, source: label, ...finding })}\n`
      : `${label}:${finding.line}:${finding.column}: disallowed GitHub mention ${finding.token} on ${options.surface}\n`, options);
  }
  const credits = attribution ? findAttribution(text, options.credits) : [];
  for (const credit of credits) {
    report(options.json
      ? `${JSON.stringify({ surface: options.surface, source: label, rule: 'attribution', ...credit })}\n`
      : `${label}:${credit.line}:${credit.column}: disallowed AI attribution (${credit.kind}) on ${options.surface}\n`, options);
  }
  return findings.length + credits.length;
}

function git(args) {
  const run = spawnSync('git', args, { encoding: 'utf8' });
  if (run.error) throw run.error;
  return run;
}

// A commit that origin/dev or origin/main already holds was checked, or merged, before this rule. A ref that is
// missing, or any other failure to tell, leaves the rule on.
function merged(rev) {
  return ['origin/dev', 'origin/main'].some((ref) => git(['merge-base', '--is-ancestor', rev, ref]).status === 0);
}

function checkCommit(rev, options) {
  const log = git(['log', '-1', '--format=%B', '--end-of-options', rev]);
  if (log.status !== 0) throw new Error(`cannot read the message of commit ${rev}`);
  return checkInput(`commit ${rev}`, log.stdout, options, { attribution: !merged(rev) });
}

export function main(argv = process.argv.slice(2)) {
  let options;
  try {
    options = parseArguments(argv);
  } catch (error) {
    process.stderr.write(`${error.message}\n${usage()}`);
    return 2;
  }

  if (options.help) {
    process.stdout.write(usage());
    return 0;
  }

  try {
    options.credits = options.creditsFile ? readCredits(options.creditsFile, { required: true }) : readCredits();
  } catch (error) {
    process.stderr.write(`${error.message}\n`);
    return 2;
  }

  let count = 0;
  if ((options.files.length === 0 && options.commits.length === 0) || options.files.includes('-')) {
    count += checkInput('<stdin>', fs.readFileSync(0, 'utf8'), options);
  }
  for (const filename of options.files.filter((value) => value !== '-')) {
    count += checkInput(filename, fs.readFileSync(filename, 'utf8'), options);
  }
  try {
    for (const rev of options.commits) {
      count += checkCommit(rev, options);
    }
  } catch (error) {
    process.stderr.write(`${error.message}\n`);
    return 2;
  }

  return count === 0 ? 0 : 1;
}

const invokedPath = process.argv[1] ? path.resolve(process.argv[1]) : '';
if (invokedPath === fileURLToPath(import.meta.url)) {
  process.exitCode = main();
}
