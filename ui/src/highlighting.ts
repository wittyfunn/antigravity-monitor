import hljs from 'highlight.js/lib/core';
import bash from 'highlight.js/lib/languages/bash';
import cpp from 'highlight.js/lib/languages/cpp';
import css from 'highlight.js/lib/languages/css';
import go from 'highlight.js/lib/languages/go';
import ini from 'highlight.js/lib/languages/ini';
import java from 'highlight.js/lib/languages/java';
import javascript from 'highlight.js/lib/languages/javascript';
import json from 'highlight.js/lib/languages/json';
import markdown from 'highlight.js/lib/languages/markdown';
import powershell from 'highlight.js/lib/languages/powershell';
import python from 'highlight.js/lib/languages/python';
import rust from 'highlight.js/lib/languages/rust';
import sql from 'highlight.js/lib/languages/sql';
import typescript from 'highlight.js/lib/languages/typescript';
import xml from 'highlight.js/lib/languages/xml';
import yaml from 'highlight.js/lib/languages/yaml';

const grammars = {
  bash, cpp, css, go, ini, java, javascript, json, markdown,
  powershell, python, rust, sql, typescript, xml, yaml,
};
for (const [name, grammar] of Object.entries(grammars)) {
  hljs.registerLanguage(name, grammar);
}
hljs.registerAliases(['mjs', 'cjs'], { languageName: 'javascript' });
hljs.registerAliases(['mts', 'cts', 'tsx'], { languageName: 'typescript' });
hljs.registerAliases(['html', 'htm', 'svg'], { languageName: 'xml' });
hljs.registerAliases(['yml'], { languageName: 'yaml' });
hljs.registerAliases(['sh', 'zsh'], { languageName: 'bash' });
hljs.registerAliases(['ps1', 'pwsh'], { languageName: 'powershell' });

const recent = new Map<string, string>();

export function escapeHtml(text: string): string {
  return String(text ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

export function highlightCode(code: string, language: string): string {
  if (!code) return '';
  if (!language || !hljs.getLanguage(language) || code.length > 48000) {
    return escapeHtml(code);
  }
  const key = language + '\0' + code;
  const cached = recent.get(key);
  if (cached !== undefined) return cached;
  const html = hljs.highlight(code, { language, ignoreIllegals: true }).value;
  if (recent.size >= 48) {
    const first = recent.keys().next().value;
    if (first !== undefined) recent.delete(first);
  }
  recent.set(key, html);
  return html;
}

function coloredLines(lines: string[], language: string): string[] {
  if (!lines.length) return [];
  const open: string[] = [];
  return highlightCode(lines.join('\n'), language).split('\n').map((line) => {
    const prefix = open.join('');
    for (const tag of line.match(/<span\b[^>]*>|<\/span>/g) || []) {
      if (tag === '</span>') open.pop();
      else open.push(tag);
    }
    return prefix + line + '</span>'.repeat(open.length);
  });
}

function fileLanguage(path: string): string {
  return path.trim().split(/[\\/]/).pop()?.split('.').at(-1)?.toLowerCase() || '';
}

export function highlightShell(cmd: string): string {
  const isPs = /(?:^|[|;&]\s*)(?:[A-Za-z]+-[A-Za-z]+\b|\$[\w:]+\s*=)|\[(?:System\.|Console\])/i.test(cmd);
  return highlightCode(cmd, isPs ? 'powershell' : 'bash');
}

export function diffRows(diff: string, path = ''): string {
  const rows: string[] = [];
  let language = fileLanguage(path);
  const pending: { mark: string; code: string }[] = [];

  function flush() {
    if (!pending.length) return;
    const before = coloredLines(pending.filter((r) => r.mark !== '+').map((r) => r.code), language);
    const after = coloredLines(pending.filter((r) => r.mark !== '-').map((r) => r.code), language);
    let bi = 0;
    let ai = 0;
    for (const row of pending) {
      const code = row.mark === '-' ? before[bi++] : row.mark === '+' ? after[ai++] : (bi++, after[ai++]);
      const cls = row.mark === '+' ? 'diff-add' : row.mark === '-' ? 'diff-del' : 'diff-ctx';
      rows.push('<span class="diff-line ' + cls + '"><span class="diff-mark">' + escapeHtml(row.mark) + '</span>' + code + '</span>');
    }
    pending.length = 0;
  }

  for (const line of diff.split(/\r?\n/)) {
    if (line.startsWith('diff --git ')) {
      flush();
      const match = /\s+b\/(.+)$/.exec(line);
      if (match) language = fileLanguage(match[1]);
      rows.push('<span class="diff-line diff-file">' + escapeHtml(line) + '</span>');
    } else if (/^(?:index |new file |deleted file |--- |\+\+\+ )/.test(line)) {
      flush();
      rows.push('<span class="diff-line diff-meta">' + escapeHtml(line) + '</span>');
    } else if (line.startsWith('@@')) {
      flush();
      rows.push('<span class="diff-line diff-hunk">' + escapeHtml(line) + '</span>');
    } else if (line.startsWith('+') || line.startsWith('-') || line.startsWith(' ')) {
      pending.push({ mark: line[0], code: line.slice(1) });
    } else {
      flush();
      rows.push('<span class="diff-line diff-ctx">' + escapeHtml(line) + '</span>');
    }
  }
  flush();
  return rows.join('\n');
}

export function renderToolOutput(toolName: string, output: string, hintPath = ''): string {
  if (!output) return '';
  let cls = 'tool-out';
  let html = escapeHtml(output);

  if (output.length <= 48000) {
    if (/^(?:diff --git |--- [^\r\n]+\r?\n\+\+\+ |@@ -\d+)/m.test(output)) {
      cls += ' diff-view';
      html = diffRows(output, hintPath);
    } else if (toolName === 'read_file' && /^\d+:\s/m.test(output)) {
      const lines = output.split(/\r?\n/);
      const parsed = lines.map((l) => /^(\s*\d+:\s?)(.*)$/.exec(l));
      const codes = parsed.filter((m): m is RegExpExecArray => m !== null).map((m) => m[2]);
      const lang = fileLanguage(hintPath);
      const colored = coloredLines(codes, lang);
      let idx = 0;
      cls += ' file-read';
      html = lines.map((line, i) => {
        const m = parsed[i];
        return m ? '<span class="read-ln">' + escapeHtml(m[1]) + '</span>' + colored[idx++] : escapeHtml(line);
      }).join('\n');
    } else if (/^\s*[\[{]/.test(output) && /[\]}]\s*$/.test(output)) {
      html = highlightCode(output, 'json');
    } else if (toolName === 'run_command' || toolName.endsWith('_run_checks')) {
      html = highlightCode(output, 'bash');
    }
  }
  return '<pre class="' + cls + '"><code>' + html + '</code></pre>';
}
