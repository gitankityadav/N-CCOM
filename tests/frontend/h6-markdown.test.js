import test from 'node:test'
import assert from 'node:assert/strict'
import { h6EvidenceRows, parseH6Markdown } from '../../src/utils/h6Markdown.js'

test('H6 Markdown headings, bold labels, and lists parse into semantic blocks', () => {
  const blocks = parseH6Markdown('## Recommended candidate\n**Score:** 72\n- Specialty match\n- Recorded capacity')
  assert.deepEqual(blocks.map(block => block.type), ['heading', 'paragraph', 'list'])
  assert.equal(blocks[1].parts[0].type, 'strong')
  assert.equal(blocks[2].items.length, 2)
})

test('H6 Markdown tables and conversational paragraphs parse without raw delimiters', () => {
  const blocks = parseH6Markdown('A concise answer.\n\n| Candidate | Score |\n| --- | ---: |\n| Candidate A | 72 |')
  assert.equal(blocks[0].type, 'paragraph')
  assert.equal(blocks[1].type, 'table')
  assert.deepEqual(blocks[1].headers.map(cell => cell[0].value), ['Candidate', 'Score'])
  assert.equal(blocks[1].rows.length, 1)
})

test('H6 Markdown links allow only HTTP(S) and raw HTML remains ordinary text', () => {
  const blocks = parseH6Markdown('[Evidence](https://example.test) <script>alert(1)</script>')
  assert.equal(blocks[0].type, 'paragraph')
  assert.equal(blocks[0].parts[0].type, 'link')
  assert.equal(blocks[0].parts[0].href, 'https://example.test/')
  assert.equal(blocks[0].parts[1].value, ' <script>alert(1)</script>')
  assert.equal(parseH6Markdown('[unsafe](javascript:alert(1))')[0].parts[0].type, 'text')
})

test('empty or missing H6 evidence renders as an empty document', () => {
  assert.deepEqual(parseH6Markdown(''), [])
  assert.deepEqual(parseH6Markdown(null), [])
})

test('two-candidate evidence preserves both backend ranks and exact score strings', () => {
  const rows = h6EvidenceRows({ ranked_candidates: [
    { rank: 1, nurse_name: 'Nurse One', score: 55, score_display: '55.0', reasons: ['Specialty match'] },
    { rank: 2, nurse_name: 'Nurse Two', score: 40, score_display: '40.25', reasons: ['Recorded capacity'] },
  ] })
  assert.deepEqual(rows, [
    { rank: 1, nurseName: 'Nurse One', score: '55.0', reasons: ['Specialty match'] },
    { rank: 2, nurseName: 'Nurse Two', score: '40.25', reasons: ['Recorded capacity'] },
  ])
})

test('single candidate evidence renders one exact candidate row', () => {
  assert.deepEqual(h6EvidenceRows({ ranked_candidates: [
    { rank: 1, nurse_name: 'Nurse One', score_display: '55.0' },
  ] }), [{ rank: 1, nurseName: 'Nurse One', score: '55.0', reasons: [] }])
})

test('general conversational Markdown remains a natural paragraph', () => {
  const blocks = parseH6Markdown('An H6 score is deterministic evidence used alongside recorded specialty and capacity factors.')
  assert.deepEqual(blocks.map(block => block.type), ['paragraph'])
})
