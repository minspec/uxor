// Read a step's name and run block from a repository workflow file (for workflow contract tests).
const indent = (line) => line.length - line.trimStart().length;
const blank = (line) => !line.trim() || line.trim().startsWith('#');
const escapeRegExp = (text) => String(text).replace(/[\\^$.*+?()[\]{}|]/g, '\\$&');

const unquote = (value) => {
    const text = value.replace(/\s+#.*$/, '').trim();
    if (/^'.*'$/.test(text)) return text.slice(1, -1).replace(/''/g, "'");
    if (/^".*"$/.test(text)) return text.slice(1, -1).replace(/\\"/g, '"');
    return text;
};

function dedent(lines) {
    const depth = Math.min(...lines.filter((line) => line.trim()).map(indent));
    return lines.map((line) => line.slice(Number.isFinite(depth) ? depth : 0));
}

export function stepIn(text, job, id) {
    const lines = text.split('\n');
    const start = lines.findIndex((line, i) => new RegExp(`^\\s+${escapeRegExp(job)}:\\s*(#.*)?$`).test(line) && lines.slice(0, i).some((l) => /^jobs:/.test(l)));
    if (start < 0) return null;
    let end = lines.findIndex((line, i) => i > start && !blank(line) && indent(line) <= indent(lines[start]));
    if (end < 0) end = lines.length;
    let searchStart = start;
    let searchEnd = end;
    let at = lines.findIndex((line, i) => i > searchStart && i < searchEnd && new RegExp(`^\\s*(- )?id:\\s*['"]?${escapeRegExp(id)}['"]?\\s*(#.*)?$`).test(line));
    if (at < 0) {
        const aliasMatch = lines.slice(start + 1, end).map((line) => /^\s+steps:\s*\*([A-Za-z0-9_-]+)\s*(#.*)?$/.exec(line)).find(Boolean);
        if (!aliasMatch) return null;
        const anchorStart = lines.findIndex((line) => new RegExp(`^\\s+steps:\\s*&${escapeRegExp(aliasMatch[1])}\\s*(#.*)?$`).test(line));
        if (anchorStart < 0) return null;
        let anchorEnd = lines.findIndex((line, i) => i > anchorStart && !blank(line) && indent(line) <= indent(lines[anchorStart]));
        if (anchorEnd < 0) anchorEnd = lines.length;
        searchStart = anchorStart;
        searchEnd = anchorEnd;
        at = lines.findIndex((line, i) => i > searchStart && i < searchEnd && new RegExp(`^\\s*(- )?id:\\s*['"]?${escapeRegExp(id)}['"]?\\s*(#.*)?$`).test(line));
        if (at < 0) return null;
    }
    let item = at;
    while (item > searchStart && !(lines[item].trimStart().startsWith('- ') && indent(lines[item]) + 2 === indent(lines[at].replace(/^(\s*)- /, '$1  ')))) item--;
    const depth = indent(lines[item]);
    const keys = depth + 2;
    let stop = lines.findIndex((line, i) => i > item && !blank(line) && indent(line) <= depth);
    if (stop < 0 || stop > searchEnd) stop = searchEnd;
    const step = { name: null, line: null, run: null };
    for (let i = item; i < stop; i++) {
        const line = i === item ? lines[i].replace(/^(\s*)- /, '$1  ') : lines[i];
        const key = /^(\s*)(name|run):\s?(.*)$/.exec(line);
        if (!key || key[1].length !== keys) continue;
        if (key[2] === 'name') {
            step.name = unquote(key[3]);
            continue;
        }
        step.line = i + 1;
        if (/^[|>][-+]?\s*(#.*)?$/.test(key[3])) {
            let last = i + 1;
            while (last < stop && (!lines[last].trim() || indent(lines[last]) > keys)) last++;
            const block = dedent(lines.slice(i + 1, last));
            step.run = (key[3].startsWith('>') ? block.join('\n').replace(/([^\n])\n(?=[^\n])/g, '$1 ') : block.join('\n')).replace(/\n+$/, '');
        } else {
            step.run = unquote(key[3]);
        }
    }
    return step;
}
