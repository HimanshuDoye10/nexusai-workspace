import { Fragment } from 'react';

const INLINE_TOKEN_RE =
  /(`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s)]+\)|\*\*[^*\n]+?\*\*|__[^_\n]+?__|\*[^*\n]+?\*)/g;
const HEADING_RE = /^(#{1,4})\s+(.+)$/;
const HR_RE = /^(-{3,}|\*{3,}|_{3,})$/;
const LIST_ITEM_RE = /^(\s*)(?:([-*\u2022])|(\d+)\.)\s+(.+)$/;
const TABLE_SEP_RE = /^\s*\|?\s*:?-{3,}:?(?:\s*\|\s*:?-{3,}:?)*\s*\|?\s*$/;

function renderInline(text) {
  if (!text) return null;
  const nodes = [];
  let lastIndex = 0;

  for (const match of text.matchAll(INLINE_TOKEN_RE)) {
    const token = match[0];
    const index = match.index ?? 0;
    if (index > lastIndex) {
      nodes.push(text.slice(lastIndex, index));
    }

    if (token.startsWith('`') && token.endsWith('`')) {
      nodes.push(
        <code key={`c-${index}`} className="md-code">
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith('[')) {
      const sep = token.indexOf('](');
      const label = token.slice(1, sep);
      const url = token.slice(sep + 2, -1);
      nodes.push(
        <a
          key={`a-${index}`}
          className="md-link"
          href={url}
          target="_blank"
          rel="noreferrer"
        >
          {label}
        </a>,
      );
    } else if (
      (token.startsWith('**') && token.endsWith('**')) ||
      (token.startsWith('__') && token.endsWith('__'))
    ) {
      nodes.push(
        <strong key={`b-${index}`} className="md-strong">
          {renderInline(token.slice(2, -2))}
        </strong>,
      );
    } else if (token.startsWith('*') && token.endsWith('*')) {
      nodes.push(
        <em key={`i-${index}`} className="md-em">
          {renderInline(token.slice(1, -1))}
        </em>,
      );
    }

    lastIndex = index + token.length;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

function splitTableRow(line) {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim());
}

function parseListBlock(lines, startIdx) {
  const firstMatch = lines[startIdx].match(LIST_ITEM_RE);
  const ordered = Boolean(firstMatch[3]);
  const baseIndent = firstMatch[1].length;
  const items = [];
  let idx = startIdx;

  while (idx < lines.length) {
    const line = lines[idx];
    if (!line.trim()) {
      // Allow single blank line only if next non-empty line continues this list
      const next = lines[idx + 1];
      const nextMatch = next ? next.match(LIST_ITEM_RE) : null;
      if (nextMatch && nextMatch[1].length >= baseIndent) {
        idx += 1;
        continue;
      }
      break;
    }

    const match = line.match(LIST_ITEM_RE);
    if (!match) break;

    const indent = match[1].length;
    const itemOrdered = Boolean(match[3]);

    if (indent < baseIndent) break;
    if (indent > baseIndent) {
      if (items.length === 0) break;
      const nested = parseListBlock(lines, idx);
      items[items.length - 1].children.push(nested.block);
      idx = nested.nextIdx;
      continue;
    }
    if (itemOrdered !== ordered) break;

    items.push({ text: match[4].trim(), children: [] });
    idx += 1;
  }

  return {
    block: { type: 'list', ordered, items },
    nextIdx: idx,
  };
}

function parseTableBlock(lines, startIdx) {
  const headers = splitTableRow(lines[startIdx]);
  const rows = [];
  let idx = startIdx + 2;
  while (idx < lines.length) {
    const line = lines[idx];
    if (!line.trim() || !line.includes('|')) break;
    rows.push(splitTableRow(line));
    idx += 1;
  }
  return { block: { type: 'table', headers, rows }, nextIdx: idx };
}

function isBlockStarter(lines, idx) {
  const trimmed = lines[idx].trim();
  if (!trimmed) return true;
  if (trimmed.startsWith('```')) return true;
  if (HR_RE.test(trimmed)) return true;
  if (HEADING_RE.test(trimmed)) return true;
  if (trimmed.startsWith('>')) return true;
  if (LIST_ITEM_RE.test(lines[idx])) return true;
  if (
    trimmed.includes('|') &&
    idx + 1 < lines.length &&
    TABLE_SEP_RE.test(lines[idx + 1])
  ) {
    return true;
  }
  return false;
}

function parseBlocks(content) {
  const lines = String(content || '')
    .replace(/\r\n?/g, '\n')
    .split('\n');
  const blocks = [];
  let idx = 0;

  while (idx < lines.length) {
    const raw = lines[idx];
    const trimmed = raw.trim();

    if (!trimmed) {
      idx += 1;
      continue;
    }

    if (trimmed.startsWith('```')) {
      const lang = trimmed.slice(3).trim();
      const codeLines = [];
      idx += 1;
      while (idx < lines.length && !lines[idx].trim().startsWith('```')) {
        codeLines.push(lines[idx]);
        idx += 1;
      }
      if (idx < lines.length) idx += 1;
      blocks.push({ type: 'code', lang, value: codeLines.join('\n') });
      continue;
    }

    if (HR_RE.test(trimmed)) {
      blocks.push({ type: 'hr' });
      idx += 1;
      continue;
    }

    const headingMatch = trimmed.match(HEADING_RE);
    if (headingMatch) {
      blocks.push({
        type: 'heading',
        level: headingMatch[1].length,
        text: headingMatch[2].trim(),
      });
      idx += 1;
      continue;
    }

    if (
      trimmed.includes('|') &&
      idx + 1 < lines.length &&
      TABLE_SEP_RE.test(lines[idx + 1])
    ) {
      const parsed = parseTableBlock(lines, idx);
      blocks.push(parsed.block);
      idx = parsed.nextIdx;
      continue;
    }

    if (trimmed.startsWith('>')) {
      const quoteLines = [];
      while (idx < lines.length && lines[idx].trim().startsWith('>')) {
        quoteLines.push(lines[idx].trim().replace(/^>\s?/, ''));
        idx += 1;
      }
      blocks.push({ type: 'blockquote', text: quoteLines.join('\n') });
      continue;
    }

    if (LIST_ITEM_RE.test(raw)) {
      const parsed = parseListBlock(lines, idx);
      blocks.push(parsed.block);
      idx = parsed.nextIdx;
      continue;
    }

    const paraLines = [];
    while (idx < lines.length && !isBlockStarter(lines, idx)) {
      paraLines.push(lines[idx].trim());
      idx += 1;
    }
    blocks.push({ type: 'paragraph', lines: paraLines });
  }

  return blocks;
}

function renderList(block, keyPrefix) {
  const Tag = block.ordered ? 'ol' : 'ul';
  return (
    <Tag key={keyPrefix} className={block.ordered ? 'md-ol' : 'md-ul'}>
      {block.items.map((item, idx) => (
        <li key={`${keyPrefix}-li-${idx}`} className="md-li">
          <span>{renderInline(item.text)}</span>
          {item.children.map((child, cIdx) =>
            renderList(child, `${keyPrefix}-li-${idx}-c-${cIdx}`),
          )}
        </li>
      ))}
    </Tag>
  );
}

function renderBlock(block, idx) {
  switch (block.type) {
    case 'heading': {
      const Tag = `h${Math.min(4, Math.max(1, block.level))}`;
      return (
        <Tag key={`b-${idx}`} className={`md-h md-h${block.level}`}>
          {renderInline(block.text)}
        </Tag>
      );
    }
    case 'hr':
      return <hr key={`b-${idx}`} className="md-hr" />;
    case 'code':
      return (
        <pre key={`b-${idx}`} className="md-pre">
          <code>{block.value}</code>
        </pre>
      );
    case 'blockquote':
      return (
        <blockquote key={`b-${idx}`} className="md-quote">
          {renderInline(block.text)}
        </blockquote>
      );
    case 'table':
      return (
        <div key={`b-${idx}`} className="md-table-wrap">
          <table className="md-table">
            <thead>
              <tr>
                {block.headers.map((h, hIdx) => (
                  <th key={`th-${hIdx}`}>{renderInline(h)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, rIdx) => (
                <tr key={`tr-${rIdx}`}>
                  {row.map((cell, cIdx) => (
                    <td key={`td-${rIdx}-${cIdx}`}>{renderInline(cell)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case 'list':
      return renderList(block, `b-${idx}`);
    case 'paragraph':
      return (
        <p key={`b-${idx}`} className="md-p">
          {block.lines.map((line, lIdx) => (
            <Fragment key={`pl-${lIdx}`}>
              {lIdx > 0 ? <br /> : null}
              {renderInline(line)}
            </Fragment>
          ))}
        </p>
      );
    default:
      return null;
  }
}

export default function MarkdownMessage({ content }) {
  const blocks = parseBlocks(content);
  if (blocks.length === 0) return null;
  return <div className="md-body">{blocks.map(renderBlock)}</div>;
}
