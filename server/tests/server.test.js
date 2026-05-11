/**
 * server.test.js
 * Unit tests for the ATS Scanner server helper functions.
 * Run with: npm test
 */

const { createPrettyOutput, parseAuditJson } = require('../server');

// ──────────────────────────────────────────────────────────────────
// createPrettyOutput
// ──────────────────────────────────────────────────────────────────
describe('createPrettyOutput', () => {
  test('includes the resume text in output', () => {
    const result = createPrettyOutput('John Doe\nSoftware Engineer', []);
    expect(result).toContain('John Doe');
    expect(result).toContain('Software Engineer');
  });

  test('includes OPTIMIZATION LOG header', () => {
    const result = createPrettyOutput('Jane Smith', []);
    expect(result).toContain('OPTIMIZATION LOG');
  });

  test('renders each iteration entry', () => {
    const history = [
      { iteration: 1, score: 72, missing: ['Docker', 'Kubernetes'], critiques: ['Missing cloud skills'] },
      { iteration: 2, score: 91, missing: [], critiques: [] },
    ];
    const result = createPrettyOutput('Resume text', history);
    expect(result).toContain('[Iteration 1]');
    expect(result).toContain('[Iteration 2]');
    expect(result).toContain('72%');
    expect(result).toContain('91%');
  });

  test('shows PERFECT MATCH when missing keywords is empty', () => {
    const history = [
      { iteration: 1, score: 97, missing: [], critiques: [] },
    ];
    const result = createPrettyOutput('Resume text', history);
    expect(result).toContain('PERFECT MATCH');
  });

  test('shows missing keyword count when keywords exist', () => {
    const history = [
      { iteration: 1, score: 60, missing: ['Python', 'AWS', 'Docker'], critiques: ['No cloud exp'] },
    ];
    const result = createPrettyOutput('Resume text', history);
    expect(result).toContain('3 Keywords');
  });

  test('handles empty history without errors', () => {
    expect(() => createPrettyOutput('Resume text', [])).not.toThrow();
  });
});

// ──────────────────────────────────────────────────────────────────
// parseAuditJson  (safe JSON extractor)
// ──────────────────────────────────────────────────────────────────
describe('parseAuditJson', () => {
  test('extracts valid JSON from clean response', () => {
    const raw = '{"score": 85, "missing_keywords": ["Docker"], "critiques": ["No cloud"]}';
    const result = parseAuditJson(raw);
    expect(result.score).toBe(85);
    expect(result.missing_keywords).toContain('Docker');
    expect(result.critiques).toContain('No cloud');
  });

  test('extracts JSON embedded in surrounding text', () => {
    const raw = 'Here is the analysis:\n{"score": 70, "missing_keywords": [], "critiques": []} \nEnd.';
    const result = parseAuditJson(raw);
    expect(result.score).toBe(70);
  });

  test('throws when no JSON object is found', () => {
    expect(() => parseAuditJson('No JSON here at all.')).toThrow();
  });

  test('score is a number between 0 and 100', () => {
    const raw = '{"score": 92, "missing_keywords": [], "critiques": []}';
    const result = parseAuditJson(raw);
    expect(typeof result.score).toBe('number');
    expect(result.score).toBeGreaterThanOrEqual(0);
    expect(result.score).toBeLessThanOrEqual(100);
  });

  test('missing_keywords is always an array', () => {
    const raw = '{"score": 55, "missing_keywords": ["React", "TypeScript"], "critiques": []}';
    const result = parseAuditJson(raw);
    expect(Array.isArray(result.missing_keywords)).toBe(true);
  });
});
