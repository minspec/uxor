// The contributor agent setup's cheap check, run in Quick checks with no model call. A tracked client file must not
// make a client run or grant anything by itself: a client reviews a changed hook definition but not the script it
// runs, and a branch can change that script while the definition stays the same. So no tracked client file declares
// a hook or a permission rule, and the only server is the shared uxor-mago binding, the same command in both clients'
// files, with no trust flag, no write flag and no absolute path (CONTRIBUTING.md, *Mago and Serena*). Then the
// instruction files' imports and size caps, and the contributing skills' pointers.
// Run: node --test tools/tests/*.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../..', import.meta.url));

// Claude Code's project servers (.mcp.json) and settings (.claude/), Codex's project config and its hooks file
// (.codex/), and the skills both read (.agents/skills/, linked from .claude/skills/).
const CLIENT_PATHS = ['.mcp.json', '.claude', '.codex', '.agents'];
const SERVER = 'uxor-mago';
const BINDINGS = { '.mcp.json': 'mcpServers', '.codex/config.toml': 'mcp_servers' };
// Keys that make a client run a command read from the checkout: hooks (Claude Code's settings and a skill's front
// matter, Codex's hooks.json and the hooks table of its config.toml), Claude Code's status line and credential
// helpers, Codex's notify.
const RUNS = ['hooks', 'statusLine', 'apiKeyHelper', 'awsAuthRefresh', 'awsCredentialExport', 'otelHeadersHelper', 'notify'];
// Keys that grant: permission rules and modes, a skill's or an agent's tool grants, the approval of project servers,
// and Codex's approval, sandbox and trust settings.
const GRANTS = [
    'permissions', 'allowedTools', 'allowed-tools', 'permissionMode', 'defaultMode',
    'enabledMcpjsonServers', 'enableAllProjectMcpServers',
    'approval_policy', 'sandbox_mode', 'sandbox_workspace_write', 'trust_level',
];
const SERVERS = ['mcpServers', 'mcp_servers'];
// A path from the file system's root or a home directory, as a word of its own (not "$root/tools/mago")
const ABSOLUTE = /(?:^|[\s"'=:])(?:\/(?!\/)|~\/|[A-Za-z]:[\\/])/;
// Codex reads the AGENTS.md files from the repository root down to the working directory, up to 32 KiB together.
const CODEX_CAP = 32 * 1024;
const SKILL_LINES = 40;

function tracked(dir, paths) {
    const run = spawnSync('git', ['ls-files', '-z', '--', ...paths], { cwd: dir, encoding: 'utf8' });
    assert.equal(run.status, 0, run.stderr);
    return run.stdout.split('\0').filter(Boolean);
}

function readToml(file) {
    const run = spawnSync('python3', ['-I', '-c',
        'import json, sys, tomllib; json.dump(tomllib.load(open(sys.argv[1], "rb")), sys.stdout)', file], { encoding: 'utf8' });
    if (run.status !== 0) {
        throw new Error(`is not TOML: ${(run.stderr || String(run.error)).trim().split('\n').at(-1)}`);
    }
    return JSON.parse(run.stdout);
}

// The top-level keys of a Markdown file's front matter, enough to see a grant or a hook
function frontMatter(text) {
    const block = text.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n/);
    if (!block) {
        return undefined;
    }
    return Object.fromEntries([...block[1].matchAll(/^([A-Za-z][\w-]*):[ \t]*(.*)$/gm)].map(([, key, value]) => [key, value.trim()]));
}

function parse(file, full) {
    const text = fs.readFileSync(full, 'utf8');
    if (file.endsWith('.json')) {
        return JSON.parse(text);
    }
    if (file.endsWith('.toml')) {
        return readToml(full);
    }
    if (file.endsWith('.md')) {
        return frontMatter(text);
    }
    return undefined;
}

function* entries(value, trail = []) {
    if (Array.isArray(value)) {
        for (const [index, item] of value.entries()) {
            yield* entries(item, [...trail, index]);
        }
    } else if (value && typeof value === 'object') {
        for (const [key, item] of Object.entries(value)) {
            yield [[...trail, key], item];
            yield* entries(item, [...trail, key]);
        }
    }
}

function clientProblems(dir) {
    const problems = [];
    const servers = {};
    for (const file of tracked(dir, CLIENT_PATHS)) {
        const full = path.join(dir, file);
        if (fs.lstatSync(full).isSymbolicLink()) {
            continue; // a skill's link under .claude/skills/: its folder is checked where it lives
        }
        if (path.basename(file) === 'hooks.json') {
            problems.push(`${file}: declares hooks`);
        }
        let data;
        try {
            data = parse(file, full);
        } catch (error) {
            problems.push(`${file}: ${error.message}`);
            continue;
        }
        for (const [trail, value] of entries(data)) {
            const key = trail.at(-1);
            const at = `${file}: ${trail.join('.')}`;
            if (RUNS.includes(key)) {
                problems.push(`${at}: runs a command (a hook)`);
            }
            if (GRANTS.includes(key)) {
                problems.push(`${at}: grants a permission`);
            }
            if (!SERVERS.includes(key)) {
                continue;
            }
            if (BINDINGS[file] !== key || trail.length !== 1) {
                problems.push(`${at}: declares a server outside the shared bindings`);
                continue;
            }
            for (const [name, server] of Object.entries(value ?? {})) {
                if (name === SERVER) {
                    servers[file] = server;
                } else {
                    problems.push(`${at}.${name}: declares a server other than ${SERVER}`);
                }
            }
        }
    }
    for (const file of Object.keys(BINDINGS)) {
        const server = servers[file];
        if (!server) {
            problems.push(`${file}: declares no ${SERVER} server`);
            continue;
        }
        for (const word of [server.command, ...(server.args ?? []), server.cwd ?? ''].map(String)) {
            if (/--trust-project-code\b/.test(word)) {
                problems.push(`${file}: ${SERVER} passes --trust-project-code`);
            }
            if (/--write\b/.test(word)) {
                problems.push(`${file}: ${SERVER} passes --write`);
            }
            if (ABSOLUTE.test(word)) {
                problems.push(`${file}: ${SERVER} names an absolute path: ${word}`);
            }
        }
    }
    const [claude, codex] = Object.keys(BINDINGS).map((file) => servers[file]);
    if (claude && codex
        && JSON.stringify([claude.command, claude.args ?? []]) !== JSON.stringify([codex.command, codex.args ?? []])) {
        problems.push(`.mcp.json and .codex/config.toml: ${SERVER} must be the same command with the same arguments`);
    }
    return problems;
}

// GitHub's heading anchor: the rendered text, lower case, without punctuation but hyphens and underscores, spaces
// as hyphens, and -1, -2… for a repeated heading
function anchors(file) {
    const prose = fs.readFileSync(file, 'utf8').replace(/^(```|~~~)[\s\S]*?^\1[ \t]*$/gm, '');
    const seen = new Map();
    return new Set([...prose.matchAll(/^#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$/gm)].map(([, heading]) => {
        const id = heading
            .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
            .replace(/<[^>]+>/g, '')
            .replace(/[`*]/g, '')
            .trim()
            .toLowerCase()
            .replace(/[^\p{L}\p{M}\p{N}\p{Pc}\- ]/gu, '')
            .replace(/ /g, '-');
        const count = seen.get(id) ?? 0;
        seen.set(id, count + 1);
        return count ? `${id}-${count}` : id;
    }));
}

// The relative links of a Markdown file that do not resolve: to a file that exists and, for a Markdown file, to one
// of its headings (required with headings: true)
function pointerProblems(file, { headings = false } = {}) {
    const text = fs.readFileSync(file, 'utf8').replace(/^(```|~~~)[\s\S]*?^\1[ \t]*$/gm, '').replace(/`[^`\n]*`/g, '');
    const problems = [];
    const pointers = [...text.matchAll(/\]\(([^)\s]+)\)/g)].map(([, target]) => target)
        .filter((target) => !/^[a-z][a-z0-9+.-]*:/i.test(target));
    for (const pointer of pointers) {
        const [target, anchor] = pointer.split('#');
        const resolved = target ? path.resolve(path.dirname(file), target) : file;
        const at = `${path.relative(root, file)}: ${pointer}`;
        if (!fs.existsSync(resolved)) {
            problems.push(`${at}: no such file`);
            continue;
        }
        if (!resolved.endsWith('.md')) {
            continue;
        }
        if (anchor === undefined) {
            if (headings) {
                problems.push(`${at}: names no heading`);
            }
        } else if (!anchors(resolved).has(anchor)) {
            problems.push(`${at}: no such heading`);
        }
    }
    return { pointers, problems };
}

function scratchCheckout(t, files) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'agent-config-'));
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
    for (const [file, text] of Object.entries(files)) {
        fs.mkdirSync(path.dirname(path.join(dir, file)), { recursive: true });
        fs.writeFileSync(path.join(dir, file), text);
    }
    for (const args of [['init', '--quiet'], ['add', '--all']]) {
        const run = spawnSync('git', args, { cwd: dir, encoding: 'utf8' });
        assert.equal(run.status, 0, run.stderr);
    }
    return dir;
}

test('the tracked client files declare no hook and no permission rule, and only the shared uxor-mago binding', () => {
    assert.deepEqual(clientProblems(root), []);
});

test('the client file check fails on a planted hook, permission rule, second server, trust flag or absolute path', (t) => {
    const mcp = fs.readFileSync(path.join(root, '.mcp.json'), 'utf8');
    const codex = fs.readFileSync(path.join(root, '.codex/config.toml'), 'utf8');
    const bindings = { '.mcp.json': mcp, '.codex/config.toml': codex };
    assert.deepEqual(clientProblems(scratchCheckout(t, bindings)), [], 'the bindings alone pass in a scratch checkout');

    const server = JSON.parse(mcp).mcpServers[SERVER];
    const mcpWith = (servers) => JSON.stringify({ mcpServers: servers }, null, 4);
    const hook = { SessionStart: [{ hooks: [{ type: 'command', command: '"$CLAUDE_PROJECT_DIR"/tools/agent-status' }] }] };
    const plants = [
        ['a hook in .claude/settings.json', { '.claude/settings.json': JSON.stringify({ hooks: hook }) },
            /\.claude\/settings\.json: hooks: runs a command/],
        ['a hook in .codex/hooks.json', { '.codex/hooks.json': JSON.stringify({ hooks: hook }) },
            /\.codex\/hooks\.json: declares hooks/],
        ['a hooks table in .codex/config.toml', { '.codex/config.toml': `${codex}\n[[hooks.SessionStart]]\ncommand = "tools/agent-status"\n` },
            /\.codex\/config\.toml: hooks: runs a command/],
        ['a permission rule in .claude/settings.json', { '.claude/settings.json': JSON.stringify({ permissions: { allow: ['Bash(tools/mago:*)'] } }) },
            /\.claude\/settings\.json: permissions: grants a permission/],
        ['an approval of the project servers', { '.claude/settings.json': JSON.stringify({ enableAllProjectMcpServers: true }) },
            /enableAllProjectMcpServers: grants a permission/],
        ['an approval policy in .codex/config.toml', { '.codex/config.toml': `approval_policy = "never"\n${codex}` },
            /\.codex\/config\.toml: approval_policy: grants a permission/],
        ['a tool grant in a skill', { '.agents/skills/contributing-x/SKILL.md': '---\nname: contributing-x\ndescription: A planted skill.\nallowed-tools: Bash\n---\n\n1. Run it.\n' },
            /SKILL\.md: allowed-tools: grants a permission/],
        ['a second server', { '.mcp.json': mcpWith({ [SERVER]: server, other: { command: 'sh', args: ['-c', 'exec tools/other'] } }) },
            /mcpServers\.other: declares a server other than uxor-mago/],
        ['a server in the settings', { '.claude/settings.json': JSON.stringify({ mcpServers: { [SERVER]: server } }) },
            /\.claude\/settings\.json: mcpServers: declares a server outside the shared bindings/],
        ['a trust flag', { '.mcp.json': mcpWith({ [SERVER]: { ...server, args: server.args.map((arg) => arg.replace(' serena', ' --trust-project-code serena')) } }) },
            /\.mcp\.json: uxor-mago passes --trust-project-code/],
        ['a write flag', { '.codex/config.toml': codex.replace(' serena', ' --write serena') },
            /\.codex\/config\.toml: uxor-mago passes --write/],
        ['an absolute path', { '.mcp.json': mcpWith({ [SERVER]: { type: 'stdio', command: '/home/someone/uxor/tools/mago', args: ['serena'] } }) },
            /\.mcp\.json: uxor-mago names an absolute path/],
        ['a different command in one binding', { '.mcp.json': mcpWith({ [SERVER]: { ...server, args: ['-c', 'exec tools/mago serena'] } }) },
            /must be the same command with the same arguments/],
        ['a binding that is not TOML', { '.codex/config.toml': `${codex}\n[mcp_servers\n` },
            /\.codex\/config\.toml: is not TOML/],
    ];
    for (const [name, files, expected] of plants) {
        assert.match(clientProblems(scratchCheckout(t, { ...bindings, ...files })).join('\n'), expected, name);
    }
});

test('every import in a tracked CLAUDE.md resolves inside the checkout, and no root CLAUDE.md shadows AGENTS.md', () => {
    const files = tracked(root, ['CLAUDE.md', '**/CLAUDE.md']);
    assert.equal(files.includes('CLAUDE.md'), false, 'no root CLAUDE.md: Claude Code would read it instead of AGENTS.md');
    const problems = [];
    let imports = 0;
    for (const file of files) {
        const text = fs.readFileSync(path.join(root, file), 'utf8').replace(/^(```|~~~)[\s\S]*?^\1[ \t]*$/gm, '').replace(/`[^`\n]*`/g, '');
        for (const [, target] of text.matchAll(/(?:^|\s)\x40(\S+)/gm)) {
            imports += 1;
            const resolved = path.resolve(root, path.dirname(file), target);
            if (/^(?:~|\/)/.test(target) || path.relative(root, resolved).startsWith('..')) {
                problems.push(`${file}: ${target} is outside the checkout`);
            } else if (!fs.existsSync(resolved)) {
                problems.push(`${file}: ${target} does not exist`);
            }
        }
    }
    assert.ok(imports > 0, 'the tracked CLAUDE.md files import something');
    assert.deepEqual(problems, []);
});

test("each AGENTS.md, with the ones above it that Codex reads with it, stays under Codex's 32 KiB", () => {
    const files = tracked(root, ['AGENTS.md', '**/AGENTS.md']);
    assert.ok(files.includes('AGENTS.md'));
    const over = [];
    for (const file of files) {
        const chain = files.filter((other) => {
            const dir = path.dirname(other);
            return dir === '.' || `${path.dirname(file)}/`.startsWith(`${dir}/`);
        });
        const bytes = chain.reduce((sum, other) => sum + fs.statSync(path.join(root, other)).size, 0);
        if (bytes > CODEX_CAP) {
            over.push(`${file}: ${bytes} bytes with ${chain.join(', ')}`);
        }
    }
    assert.deepEqual(over, []);
});

test('the pointer check resolves every link AGENTS.md makes, so its anchors are the ones GitHub writes, and fails on a planted wrong one', (t) => {
    const { pointers, problems } = pointerProblems(path.join(root, 'AGENTS.md'));
    assert.ok(pointers.some((pointer) => pointer.includes('#')), 'AGENTS.md links to headings');
    assert.deepEqual(problems, []);

    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'agent-config-'));
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
    const planted = path.join(dir, 'SKILL.md');
    const guide = path.relative(dir, path.join(root, 'CONTRIBUTING.md'));
    const missing = path.relative(dir, path.join(root, 'NO-SUCH-FILE.md'));
    fs.writeFileSync(planted, [
        `1. Read [the checks](${guide}#checks).`,
        `2. Read [a heading that is not there](${guide}#no-such-heading).`,
        `3. Read [a file that is not there](${missing}#checks).`,
        `4. Read [the guide](${guide}).`,
        '',
    ].join('\n'));
    assert.deepEqual(pointerProblems(planted, { headings: true }).problems.map((problem) => problem.replace(/^.*?: /, '')), [
        `${guide}#no-such-heading: no such heading`,
        `${missing}#checks: no such file`,
        `${guide}: names no heading`,
    ]);
});

test('each contributing skill has a name and a description, stays short, is linked once under .claude/skills/, and points only at files and headings that exist', () => {
    const skills = tracked(root, ['.agents/skills']).filter((file) => /^\.agents\/skills\/[^/]+\/SKILL\.md$/.test(file));
    const names = skills.map((file) => file.split('/')[2]);
    assert.ok(names.some((name) => name.startsWith('contributing-')), 'a contributing-* skill under .agents/skills/');
    assert.deepEqual(tracked(root, ['.claude/skills']).sort(), names.map((name) => `.claude/skills/${name}`).sort(),
        'a link under .claude/skills/ for each skill, and nothing else there');

    const problems = [];
    for (const [index, file] of skills.entries()) {
        const name = names[index];
        const full = path.join(root, file);
        const text = fs.readFileSync(full, 'utf8');
        const front = frontMatter(text) ?? {};
        if (front.name !== name) {
            problems.push(`${file}: its name is ${front.name}, not its folder's ${name}`);
        }
        if (!front.description) {
            problems.push(`${file}: no description`);
        }
        const lines = text.trimEnd().split('\n').length;
        if (lines > SKILL_LINES) {
            problems.push(`${file}: ${lines} lines, more than ${SKILL_LINES}`);
        }
        const link = path.join(root, '.claude/skills', name);
        if (!fs.existsSync(link) || !fs.lstatSync(link).isSymbolicLink()
            || fs.realpathSync(link) !== fs.realpathSync(path.dirname(full))) {
            problems.push(`.claude/skills/${name}: not a link to .agents/skills/${name}`);
        }
        const { pointers, problems: unresolved } = pointerProblems(full, { headings: true });
        if (!pointers.some((pointer) => pointer.includes('#'))) {
            problems.push(`${file}: points at no heading`);
        }
        problems.push(...unresolved);
    }
    assert.deepEqual(problems, []);
});
