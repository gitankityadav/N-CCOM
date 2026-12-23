function inlineParts(value) {
  const text = String(value ?? '')
  const pattern = /(\*\*[^*]+\*\*|(?<!\*)\*[^*]+\*(?!\*)|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s)]+\))/g
  const parts = []
  let cursor = 0
  for (const match of text.matchAll(pattern)) {
    if (match.index > cursor) parts.push({ type: 'text', value: text.slice(cursor, match.index) })
    const token = match[0]
    if (token.startsWith('**')) parts.push({ type: 'strong', value: token.slice(2, -2) })
    else if (token.startsWith('*')) parts.push({ type: 'emphasis', value: token.slice(1, -1) })
    else if (token.startsWith('`')) parts.push({ type: 'code', value: token.slice(1, -1) })
    else {
      const link = token.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/)
      let safeHref = ''
      try {
        const parsed = new URL(link?.[2] || '')
        if (parsed.protocol === 'https:' || parsed.protocol === 'http:') safeHref = parsed.href
      } catch { /* Keep invalid links as ordinary text. */ }
      parts.push(safeHref
        ? { type: 'link', value: link[1], href: safeHref }
        : { type: 'text', value: token })
    }
    cursor = match.index + token.length
  }
  if (cursor < text.length) parts.push({ type: 'text', value: text.slice(cursor) })
  return parts
}

function cells(line) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(cell => cell.trim())
}

function isTableDivider(line) {
  return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line)
}

export function parseH6Markdown(value) {
  const lines = String(value ?? '').replace(/\r\n?/g, '\n').split('\n')
  const blocks = []
  for (let index = 0; index < lines.length;) {
    const line = lines[index]
    if (!line.trim()) { index += 1; continue }

    const fence = line.match(/^\s*```(?:[\w-]+)?\s*$/)
    if (fence) {
      const code = []
      index += 1
      while (index < lines.length && !/^\s*```\s*$/.test(lines[index])) code.push(lines[index++])
      if (index < lines.length) index += 1
      blocks.push({ type: 'code-block', value: code.join('\n') })
      continue
    }

    const heading = line.match(/^\s*(#{1,6})\s+(.+?)\s*#*\s*$/)
    if (heading) {
      blocks.push({ type: 'heading', level: Math.min(heading[1].length, 4), parts: inlineParts(heading[2]) })
      index += 1
      continue
    }

    if (index + 1 < lines.length && line.includes('|') && isTableDivider(lines[index + 1])) {
      const headers = cells(line).map(inlineParts)
      index += 2
      const rows = []
      while (index < lines.length && lines[index].includes('|') && lines[index].trim()) {
        rows.push(cells(lines[index]).map(inlineParts)); index += 1
      }
      blocks.push({ type: 'table', headers, rows })
      continue
    }

    if (/^\s*(?:---+|\*\*\*+)\s*$/.test(line)) {
      blocks.push({ type: 'divider' }); index += 1; continue
    }

    const quote = line.match(/^\s*>\s?(.*)$/)
    if (quote) {
      const quoted = []
      while (index < lines.length) {
        const match = lines[index].match(/^\s*>\s?(.*)$/)
        if (!match) break
        quoted.push(match[1]); index += 1
      }
      blocks.push({ type: 'quote', parts: inlineParts(quoted.join(' ')) })
      continue
    }

    const listItem = line.match(/^\s*(?:[-+*]\s+|\d+[.)]\s+)(.+)$/)
    if (listItem) {
      const ordered = /^\s*\d+[.)]\s+/.test(line)
      const items = []
      while (index < lines.length) {
        const match = lines[index].match(/^\s*(?:[-+*]\s+|\d+[.)]\s+)(.+)$/)
        if (!match || ordered !== /^\s*\d+[.)]\s+/.test(lines[index])) break
        items.push(inlineParts(match[1])); index += 1
      }
      blocks.push({ type: 'list', ordered, items })
      continue
    }

    const paragraph = [line.trim()]
    index += 1
    while (index < lines.length && lines[index].trim() &&
      !/^\s*(?:#{1,6}\s|[-+*]\s+|\d+[.)]\s+|>\s?|```)/.test(lines[index]) &&
      !(lines[index].includes('|') && index + 1 < lines.length && isTableDivider(lines[index + 1])) &&
      !/^\s*(?:---+|\*\*\*+)\s*$/.test(lines[index])) {
      paragraph.push(lines[index].trim()); index += 1
    }
    blocks.push({ type: 'paragraph', parts: inlineParts(paragraph.join(' ')) })
  }
  return blocks
}

export function h6EvidenceRows(value) {
  const candidates = Array.isArray(value?.ranked_candidates) ? value.ranked_candidates : []
  return candidates.map((candidate, index) => ({
    rank: Number.isInteger(candidate?.rank) ? candidate.rank : index + 1,
    nurseName: String(candidate?.nurse_name || 'Name not recorded'),
    score: candidate?.score_display == null ? 'Not recorded' : String(candidate.score_display),
    reasons: Array.isArray(candidate?.reasons) ? candidate.reasons.map(String) : [],
  }))
}
