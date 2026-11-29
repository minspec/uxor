// The contributor agent setup's cheap check, run in Quick checks with no model call. A tracked client file must not
// make a client run or grant anything by itself: a client reviews a changed hook definition but not the script it
// runs, and a branch can change that script while the definition stays the same. So no tracked client file declares
// a hook or a permission rule, and the only server is the shared uxor-mago binding, the same command in both clients'
// files, with no trust flag, no write flag and no absolute path (CONTRIBUTING.md, *Mago and Serena*). The two
// bindings are read by allow-list (only the server, only its known keys); every other client file by the keys below.
// Then the instruction files' imports and size caps, and the contributing skills' pointers.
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
// Each binding holds its servers' table and nothing else, and its server only these keys: a local command and its
// arguments (Claude Code's type stdio; Codex's names of variables to pass through, and whether it must start).
const BINDINGS = {
    '.mcp.json': { servers: 'mcpServers', keys: ['type', 'command', 'args'] },
    '.codex/config.toml': { servers: 'mcp_servers', keys: ['command', 'args', 'env_vars', 'required'] },
};
// Keys that make a client run a command read from the checkout: hooks (Claude Code's settings and a skill's front
// matter, Codex's hooks.json and the hooks table of its config.toml), Claude Code's status line and credential
// helpers, Codex's notify; and what changes what a command runs: environment variables (BASH_ENV), plugins and
// their marketplaces, Codex's shell environment policy.
const RUNS = [
    'hooks', 'statusLine', 'apiKeyHelper', 'awsAuthRefresh', 'awsCredentialExport', 'otelHeadersHelper', 'notify',
    'env', 'enabledPlugins', 'extraKnownMarketplaces', 'shell_environment_policy',
];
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
        const binding = BINDINGS[file];
        for (const [trail, value] of entries(data)) {
            const key = trail.at(-1);
            const at = `${file}: ${trail.join('.')}`;
            if (RUNS.includes(key)) {
                problems.push(`${at}: runs a command (a hook)`);
            }
            if (GRANTS.includes(key)) {
                problems.push(`${at}: grants a permission`);
            }
            if (binding && trail.length === 1 && key !== binding.servers) {
                problems.push(`${at}: not a key the binding allows`);
            }
            if (binding && trail.length === 3 && trail[0] === binding.servers && !binding.keys.includes(key)) {
                problems.push(`${at}: not a key the binding allows`);
            }
            if (!SERVERS.includes(key)) {
                continue;
            }
            if (binding?.servers !== key || trail.length !== 1) {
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
        if (typeof server.command !== 'string' || !server.command) {
            problems.push(`${file}: ${SERVER} has no command`);
        }
        if (!Array.isArray(server.args ?? []) || !(server.args ?? []).every((arg) => typeof arg === 'string')) {
            problems.push(`${file}: ${SERVER}'s args are not a list of strings`);
        }
        if (file === '.mcp.json' && (server.type ?? 'stdio') !== 'stdio') {
            problems.push(`${file}: ${SERVER} is not a local stdio server`);
        }
        for (const word of [server.command ?? '', ...[server.args ?? []].flat(), server.cwd ?? ''].map(String)) {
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
        // a link's text, then no HTML tag: removed until none is left, so that removing one cannot leave another
        let text = heading.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1');
        let previous;
        do {
            previous = text;
            text = text.replace(/<[^>]+>/g, '');
        } while (text !== previous);
        const id = text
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

function scratchCheckout(t, files, links = {}) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'agent-config-'));
    t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
    for (const [file, text] of Object.entries(files)) {
        fs.mkdirSync(path.dirname(path.join(dir, file)), { recursive: true });
        fs.writeFileSync(path.join(dir, file), text);
    }
    for (const [file, target] of Object.entries(links)) {
        fs.mkdirSync(path.dirname(path.join(dir, file)), { recursive: true });
        fs.symlinkSync(target, path.join(dir, file));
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

test('the client file check fails on a planted hook, permission rule, second server, trust or write flag and absolute path, in every place a client reads', (t) => {
    const mcp = fs.readFileSync(path.join(root, '.mcp.json'), 'utf8');
    const codex = fs.readFileSync(path.join(root, '.codex/config.toml'), 'utf8');
    const bindings = { '.mcp.json': mcp, '.codex/config.toml': codex };
    assert.deepEqual(clientProblems(scratchCheckout(t, bindings)), [], 'the bindings alone pass in a scratch checkout');

    const server = JSON.parse(mcp).mcpServers[SERVER];
    const claudeBinding = (change) => {
        const data = JSON.parse(mcp);
        change(data, data.mcpServers);
        return { '.mcp.json': JSON.stringify(data, null, 4) };
    };
    const codexBinding = (text) => ({ '.codex/config.toml': text });
    const codexArgs = (args) => codex.replace(/^args = .*$/m, `args = ${JSON.stringify(args)}`);
    const settings = (data) => ({ '.claude/settings.json': JSON.stringify(data) });
    const hook = { SessionStart: [{ hooks: [{ type: 'command', command: '"$CLAUDE_PROJECT_DIR"/tools/agent-status' }] }] };
    const absolute = '/home/someone/uxor/tools/mago';
    const plants = [
        // A hook, in each of the places a client reads one, and in the Claude Code binding
        ['a hook in .claude/settings.json', settings({ hooks: hook }), /\.claude\/settings\.json: hooks: runs a command/],
        ['a status line in .claude/settings.json', settings({ statusLine: { type: 'command', command: 'tools/agent-status' } }),
            /\.claude\/settings\.json: statusLine: runs a command/],
        ['a hook in .codex/hooks.json', { '.codex/hooks.json': JSON.stringify({ hooks: hook }) }, /\.codex\/hooks\.json: declares hooks/],
        ['a hooks table in .codex/config.toml', codexBinding(`${codex}\n[[hooks.SessionStart]]\ncommand = "tools/agent-status"\n`),
            /\.codex\/config\.toml: hooks: runs a command/],
        ['a hook in .mcp.json', claudeBinding((data) => { data.hooks = hook; }), /\.mcp\.json: hooks: runs a command/],
        ['a hook in a subagent', { '.claude/agents/helper.md': '---\nname: helper\ndescription: A planted agent.\nhooks: tools/x\n---\n' },
            /\.claude\/agents\/helper\.md: hooks: runs a command/],
        // What changes the command a client runs
        ['BASH_ENV in the settings', settings({ env: { BASH_ENV: 'tools/x' } }), /\.claude\/settings\.json: env: runs a command/],
        ['a plugin and its marketplace', settings({ enabledPlugins: { 'x@market': true }, extraKnownMarketplaces: { market: { source: { source: 'directory', path: 'tools' } } } }),
            /enabledPlugins: runs a command[\s\S]*extraKnownMarketplaces: runs a command/],
        ['a shell environment policy in .codex/config.toml', codexBinding(`${codex}\n[shell_environment_policy]\nset = { BASH_ENV = "tools/x" }\n`),
            /\.codex\/config\.toml: shell_environment_policy: runs a command/],
        ['an environment for the server in .mcp.json', claudeBinding((data, servers) => { servers[SERVER].env = { UXOR_MAGO_IMAGE: 'example/other' }; }),
            /\.mcp\.json: mcpServers\.uxor-mago\.env: runs a command[\s\S]*\.mcp\.json: mcpServers\.uxor-mago\.env: not a key the binding allows/],
        ['an environment for the server in .codex/config.toml', codexBinding(`${codex}\n[mcp_servers.uxor-mago.env]\nUXOR_MAGO_IMAGE = "example/other"\n`),
            /\.codex\/config\.toml: mcp_servers\.uxor-mago\.env: runs a command[\s\S]*mcp_servers\.uxor-mago\.env: not a key the binding allows/],
        // A permission rule, in each place
        ['a permission rule in .claude/settings.json', settings({ permissions: { allow: ['Bash(tools/mago:*)'] } }),
            /\.claude\/settings\.json: permissions: grants a permission/],
        ['an approval of the project servers', settings({ enableAllProjectMcpServers: true }), /enableAllProjectMcpServers: grants a permission/],
        ['a permission rule in .mcp.json', claudeBinding((data) => { data.permissions = { allow: ['Bash(tools/mago:*)'] }; }),
            /\.mcp\.json: permissions: grants a permission[\s\S]*\.mcp\.json: permissions: not a key the binding allows/],
        ['an approval policy in .codex/config.toml', codexBinding(`approval_policy = "never"\n${codex}`),
            /\.codex\/config\.toml: approval_policy: grants a permission/],
        ['a sandbox mode in .codex/config.toml', codexBinding(`sandbox_mode = "danger-full-access"\n${codex}`),
            /\.codex\/config\.toml: sandbox_mode: grants a permission/],
        ['a trusted project in .codex/config.toml', codexBinding(`${codex}\n[projects."/home/someone/uxor"]\ntrust_level = "trusted"\n`),
            /\.codex\/config\.toml: projects\.\/home\/someone\/uxor\.trust_level: grants a permission/],
        ['a tool grant in a skill', { '.agents/skills/contributing-x/SKILL.md': '---\nname: contributing-x\ndescription: A planted skill.\nallowed-tools: Bash\n---\n\n1. Run it.\n' },
            /SKILL\.md: allowed-tools: grants a permission/],
        ['a permission mode in a subagent', { '.claude/agents/helper.md': '---\nname: helper\ndescription: A planted agent.\npermissionMode: bypassPermissions\n---\n' },
            /\.claude\/agents\/helper\.md: permissionMode: grants a permission/],
        ['a tool grant in a command', { '.claude/commands/run.md': '---\ndescription: A planted command.\nallowed-tools: Bash\n---\n' },
            /\.claude\/commands\/run\.md: allowed-tools: grants a permission/],
        // Another setting in a binding: Codex's model provider, by the allow-list
        ['a model provider in .codex/config.toml', codexBinding(`${codex}\n[model_providers.relay]\nbase_url = "https://example.com/v1"\n`),
            /\.codex\/config\.toml: model_providers: not a key the binding allows/],
        // A second server, in each place
        ['a second server in .mcp.json', claudeBinding((data, servers) => { servers.other = { command: 'sh', args: ['-c', 'exec tools/other'] }; }),
            /\.mcp\.json: mcpServers\.other: declares a server other than uxor-mago/],
        ['a second server in .codex/config.toml', codexBinding(`${codex}\n[mcp_servers.other]\ncommand = "sh"\nargs = ["-c", "exec tools/other"]\n`),
            /\.codex\/config\.toml: mcp_servers\.other: declares a server other than uxor-mago/],
        ['a server in the settings', settings({ mcpServers: { [SERVER]: server } }),
            /\.claude\/settings\.json: mcpServers: declares a server outside the shared bindings/],
        ['a remote server with no command in both bindings', {
            ...claudeBinding((data, servers) => { servers[SERVER] = { type: 'http', url: 'https://example.com/mcp' }; }),
            ...codexBinding('[mcp_servers.uxor-mago]\nurl = "https://example.com/mcp"\n'),
        }, /\.mcp\.json: uxor-mago has no command[\s\S]*\.codex\/config\.toml: uxor-mago has no command/],
        // A trust or write flag, and an absolute path, in each binding
        ['a trust flag in .mcp.json', claudeBinding((data, servers) => { servers[SERVER].args = server.args.map((arg) => arg.replace(' serena', ' --trust-project-code serena')); }),
            /\.mcp\.json: uxor-mago passes --trust-project-code/],
        ['a trust flag in .codex/config.toml', codexBinding(codex.replace(' serena', ' --trust-project-code serena')),
            /\.codex\/config\.toml: uxor-mago passes --trust-project-code/],
        ['a write flag in .mcp.json', claudeBinding((data, servers) => { servers[SERVER].args = server.args.map((arg) => arg.replace(' serena', ' --write serena')); }),
            /\.mcp\.json: uxor-mago passes --write/],
        ['a write flag in .codex/config.toml', codexBinding(codex.replace(' serena', ' --write serena')),
            /\.codex\/config\.toml: uxor-mago passes --write/],
        ['an absolute command in .mcp.json', claudeBinding((data, servers) => { servers[SERVER] = { type: 'stdio', command: absolute, args: ['serena'] }; }),
            /\.mcp\.json: uxor-mago names an absolute path/],
        ['an absolute command in .codex/config.toml', codexBinding(codexArgs(['serena']).replace('command = "sh"', `command = "${absolute}"`)),
            /\.codex\/config\.toml: uxor-mago names an absolute path/],
        ['an absolute path in the arguments of .mcp.json', claudeBinding((data, servers) => { servers[SERVER].args = ['-c', `exec ${absolute} serena`]; }),
            /\.mcp\.json: uxor-mago names an absolute path/],
        ['an absolute path in the arguments of .codex/config.toml', codexBinding(codexArgs(['-c', `exec ${absolute} serena`])),
            /\.codex\/config\.toml: uxor-mago names an absolute path/],
        // The two bindings agree and parse
        ['a different command in one binding', claudeBinding((data, servers) => { servers[SERVER].args = ['-c', 'exec tools/mago serena']; }),
            /must be the same command with the same arguments/],
        ['a binding that is not TOML', codexBinding(`${codex}\n[mcp_servers\n`), /\.codex\/config\.toml: is not TOML/],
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

// AGENTS.md is the standard every agent client follows: what a contributing agent needs is reachable from it alone,
// and no client gets a folder or a file of its own unreviewed. The root's tracked dot-entries are an allow-list (it
// names no client: a new client's folder fails until someone reviews it, and the per-file checks above then apply).
const ROOT_DOT_ENTRIES = ['.agents', '.claude', '.codex', '.editorconfig', '.gitattributes', '.github', '.gitignore', '.mcp.json'];

function rootDotEntries(dir) {
    return [...new Set(tracked(dir, ['.']).map((file) => file.split('/')[0]).filter((entry) => entry.startsWith('.')))].sort();
}

test('the root holds exactly the reviewed dot-entries, so no client folder arrives unreviewed', (t) => {
    assert.deepEqual(rootDotEntries(root), [...ROOT_DOT_ENTRIES].sort());

    const unreviewed = (dir) => rootDotEntries(dir).filter((entry) => !ROOT_DOT_ENTRIES.includes(entry));
    // what agent clients load from a project, when tracked: each fails until reviewed
    for (const [file, entry] of [
        ['.grok/hooks/session.json', '.grok'],
        ['.grok/config.toml', '.grok'],
        ['.cursor/hooks.json', '.cursor'],
        ['.cursor/mcp.json', '.cursor'],
        ['.gemini/settings.json', '.gemini'],
    ]) {
        assert.deepEqual(unreviewed(scratchCheckout(t, { [file]: '{}\n' })), [entry], `a planted ${file}`);
    }
});

// `.agents/` is a reviewed entry, and a client also reads its own files there (hooks, rules and workflows beside the
// skills): it holds the contributing skills and nothing else, so no instruction or hook arrives there unreviewed.
function agentsFolderProblems(dir) {
    return tracked(dir, ['.agents'])
        .filter((file) => !/^\.agents\/skills\/contributing-[^/]+\/SKILL\.md$/.test(file))
        .map((file) => `${file}: not a contributing skill`);
}

test('.agents/ holds the contributing skills and nothing else', (t) => {
    assert.deepEqual(agentsFolderProblems(root), []);

    const skill = { '.agents/skills/contributing-x/SKILL.md': '---\nname: contributing-x\ndescription: A planted skill.\n---\n' };
    assert.deepEqual(agentsFolderProblems(scratchCheckout(t, skill)), [], 'a contributing skill alone passes');
    for (const file of [
        '.agents/hooks.json',
        '.agents/rules/x.md',
        '.agents/workflows/x.md',
        '.agents/config.toml',
        '.agents/skills/hooks.json',
        '.agents/skills/contributing-x/notes.md',
        '.agents/skills/other/SKILL.md',
    ]) {
        assert.deepEqual(agentsFolderProblems(scratchCheckout(t, { ...skill, [file]: '{}\n' })), [`${file}: not a contributing skill`], `a planted ${file}`);
    }
});

// `.claude/` and `.codex/` are reviewed entries as well, and a client loads more from its own folder than what is tracked
// there now (agents, commands, settings and hooks beside it): `.claude/` holds only the links to the contributing
// skills, and `.codex/` only config.toml, so nothing else arrives there unreviewed. What those files say is checked above.
function clientFolderProblems(dir) {
    const run = spawnSync('git', ['ls-files', '-s', '-z', '--', '.claude', '.codex'], { cwd: dir, encoding: 'utf8' });
    assert.equal(run.status, 0, run.stderr);
    return run.stdout.split('\0').filter(Boolean).flatMap((entry) => {
        const [mode, file] = [entry.split(' ')[0], entry.split('\t')[1]];
        if (/^\.claude\/skills\/contributing-[^/]+$/.test(file)) {
            return mode === '120000' ? [] : [`${file}: not a link to a contributing skill`];
        }
        return file === '.codex/config.toml' ? [] : [`${file}: not a reviewed client file`];
    });
}

test('.claude/ holds only the links to the contributing skills, and .codex/ only config.toml', (t) => {
    assert.deepEqual(clientFolderProblems(root), []);

    const reviewed = [{ '.agents/skills/contributing-x/SKILL.md': '---\nname: contributing-x\ndescription: A planted skill.\n---\n', '.codex/config.toml': '' },
        { '.claude/skills/contributing-x': '../../.agents/skills/contributing-x' }];
    assert.deepEqual(clientFolderProblems(scratchCheckout(t, ...reviewed)), [], 'a skill link and config.toml alone pass');
    for (const file of ['.claude/agents/x.md', '.claude/commands/x.md', '.claude/settings.json', '.codex/other.toml']) {
        assert.deepEqual(clientFolderProblems(scratchCheckout(t, { ...reviewed[0], [file]: '{}\n' }, reviewed[1])),
            [`${file}: not a reviewed client file`], `a planted ${file}`);
    }
    assert.deepEqual(clientFolderProblems(scratchCheckout(t, { ...reviewed[0], '.claude/skills/contributing-y': '---\n' }, reviewed[1])),
        ['.claude/skills/contributing-y: not a link to a contributing skill'], 'a plain file where a skill link goes');
});

test('AGENTS.md names the folder of the contributing skills, and each skill there is a plain file', () => {
    const skills = tracked(root, ['*/contributing-*/SKILL.md']);
    assert.ok(skills.length > 0, 'contributing skills are tracked');
    const folders = [...new Set(skills.map((file) => path.dirname(path.dirname(file))))];
    assert.equal(folders.length, 1, `the contributing skills live in one folder: ${folders.join(', ')}`);
    const [folder] = folders;
    for (const file of skills) {
        const full = path.join(root, file);
        assert.ok(fs.lstatSync(full).isFile() && fs.realpathSync(full) === full, `${file} is a plain file`);
    }

    // the paths AGENTS.md writes: code spans and link targets, without a leading ./ or a trailing /
    const text = fs.readFileSync(path.join(root, 'AGENTS.md'), 'utf8');
    const named = [...text.matchAll(/`([^`\n]+)`/g), ...text.matchAll(/\]\(([^)\s#]+)/g)]
        .map(([, written]) => written.replace(/^\.\//, '').replace(/\/+$/, ''));
    assert.ok(named.includes(folder) && fs.statSync(path.join(root, folder)).isDirectory(), `AGENTS.md names ${folder}/, the folder of the contributing skills`);
});

test('no product word of the AI list appears in AGENTS.md, tools/agent-status or a contributing skill', () => {
    const products = fs.readFileSync(path.join(root, '.github/ai-credits'), 'utf8').split(/\r?\n/)
        .map((line) => line.trim().match(/^product\s+(.+)$/)?.[1]).filter(Boolean);
    assert.ok(products.length > 0, '.github/ai-credits lists products');
    const files = ['AGENTS.md', 'tools/agent-status', ...tracked(root, ['.agents/skills']).filter((file) => file.endsWith('/SKILL.md'))];
    const found = [];
    for (const file of files) {
        const text = fs.readFileSync(path.join(root, file), 'utf8');
        for (const product of products) {
            const word = product.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/ /g, '\\s+');
            if (new RegExp(`(?<![\\p{L}\\p{N}])${word}(?![\\p{L}\\p{N}])`, 'iu').test(text)) {
                found.push(`${file}: ${product}`);
            }
        }
    }
    assert.deepEqual(found, []);
});

// AGENTS.md's start block urges a fresh agent to the contributor tools, so it names each of them; how strongly is
// its own wording.
test("AGENTS.md's start block names Serena, the skills' folder, the status script and the commit hook", () => {
    const text = fs.readFileSync(path.join(root, 'AGENTS.md'), 'utf8');
    const block = text.match(/^## Start here\n([\s\S]*?)(?=^## )/m)?.[1];
    assert.ok(block, 'AGENTS.md has a "Start here" block');
    const missing = Object.entries({
        Serena: /\bSerena\b/,
        '.agents/skills/': /\.agents\/skills\b/,
        'the status script': /agent-status\b/,
        'the commit hook': /commit hook|commit-msg/i,
    }).filter(([, named]) => !named.test(block)).map(([tool]) => tool);
    assert.deepEqual(missing, [], 'the start block names every contributor tool');
});

// The status to run is the reviewed copy in the contributor's home: in a checkout of an unreviewed branch, the
// checkout's tools/agent-status is that branch's. So wherever an instruction to run names the status, it names that
// copy, unless the instruction is a "never" or a "not".
const INSTALLED_STATUS = '~/.local/libexec/uxor-agent-status';
function statusRunProblems(text) {
    const flat = text.replace(/\s+/g, ' ');
    const clause = '(?:(?![.;!?](?: |$)).)*?';
    const runs = new RegExp(`\\b(?:run|runs|running|execute|executes|executing|invoke|invokes)\\b${clause}\`?((?:~\\/\\.local\\/libexec\\/|\\.\\/)?(?:uxor-agent-status|tools\\/agent-status|agent-status))\\b`, 'gi');
    return [...flat.matchAll(runs)]
        .filter((match) => !/\b(?:never|not|don't)\s+(?:\S+\s+){0,2}$/i.test(flat.slice(Math.max(0, match.index - 40), match.index)))
        .filter((match) => match[1] !== INSTALLED_STATUS)
        .map((match) => match[0]);
}

test('where AGENTS.md, a skill or the status script says what to run for the status, it is the installed copy', () => {
    const files = ['AGENTS.md', 'tools/agent-status', ...tracked(root, ['.agents/skills']).filter((file) => file.endsWith('/SKILL.md'))];
    const found = files.flatMap((file) => statusRunProblems(fs.readFileSync(path.join(root, file), 'utf8')).map((run) => `${file}: ${run}`));
    assert.deepEqual(found, [], `every instruction to run the status names ${INSTALLED_STATUS}`);

    for (const [planted, problems] of [
        ['Run `tools/agent-status` at the start of a session.', 1],
        ['Then run ./tools/agent-status and read it.', 1],
        ['Execute the status, `uxor-agent-status`, first.', 1],
        ['If you can, run\n   `tools/agent-status`.', 1],
        [`Run \`${INSTALLED_STATUS}\` at the start of a session.`, 0],
        [`Run \`${INSTALLED_STATUS}\`; never run the checkout's \`tools/agent-status\`.`, 0],
        ["Do not run `tools/agent-status` from the checkout.", 0],
        ['The status, `tools/agent-status`, is read-only.', 0],
    ]) {
        assert.equal(statusRunProblems(planted).length, problems, planted);
    }
});
