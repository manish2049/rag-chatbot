// Run with: node --test tests/
const test = require('node:test');
const assert = require('node:assert');
const {render} = require('../public/render.js');
const libs = {katex: require('../public/vendor/katex/katex.min.js'), markdownit: require('../public/vendor/markdown-it.min.js')};

const html = (text, ids) => render(text, libs, ids);
// What a reader sees: KaTeX keeps the TeX source in a hidden MathML annotation.
const visible = out => out.replace(/<annotation[\s\S]*?<\/annotation>/g, '').replace(/<[^>]+>/g, '');
const mathCount = out => (out.match(/class="katex"/g) || []).length;

test('inline and block math render without raw delimiters', () => {
  for (const text of ['$ \\frac{230}{5} = 46 $', '$\\frac{230}{5} = 46$', '\\( x^2 + y_1 \\)', '$$\\sqrt{2} \\times a^{3}$$',
    '\\[\n E = mc^2 \n\\]', '$x$', '$n = 5$', '`$x^2$`', '```latex\n\\frac{a}{b}\n```', 'so \\frac{1}{2} of it',
    '\\begin{aligned} a &= 1 \\\\ b &= 2 \\end{aligned}']) {
    const out = html(text);
    assert.strictEqual(mathCount(out), 1, text);
    assert.doesNotMatch(visible(out), /\$|\\frac|\\\(|\\\[|\\begin/, text);
    assert.doesNotMatch(out, /math-fallback/, text);
  }
});

test('percent inside math is not swallowed as a LaTeX comment', () => {
  const out = html('$12.5% + 3 = 15.5$');
  assert.match(visible(out), /12\.5%/);
  assert.match(visible(out), /15\.5/);
});

test('money, percentages and ordinary text are left alone', () => {
  for (const text of ['It costs $5 and then $10 more.', 'Between $5,000-$6,000 a year.', 'Pay $ 5 to $ 10 today.',
    'Up 12.5% to ₹4,500 and €3.20, i.e. 230 / 5 = 46.', 'Escaped \\$7 and snake_case_name stay.', 'A fee of $5/$10.']) {
    const out = html(text);
    assert.strictEqual(mathCount(out), 0, text);
    assert.strictEqual(visible(out).trim(), text.replace('\\$', '$'), text);
  }
});

test('plain exponents and subscripts from notes are raised and lowered', () => {
  const out = html('10^23 and H_2O, m_1, v^2; keep snake_case, file_2024 and `a^2`.');
  assert.match(out, /10<sup>23<\/sup>/);
  assert.match(out, /H<sub>2<\/sub>O/);
  assert.match(out, /m<sub>1<\/sub>/);
  assert.match(out, /snake_case, file_2024/);
  assert.match(out, /<code>a\^2<\/code>/);
});

test('symbols written without delimiters become characters', () => {
  assert.match(visible(html('3 \\times 4 \\approx 12')), /3 × 4 ≈ 12/);
});

test('broken LaTeX falls back to readable text', () => {
  const out = html('$\\frac{1}{$ and $$\\badcommand{x} = \\frac{3}{4}$$');
  assert.doesNotMatch(visible(out), /\$\$|\\badcommand|\\frac\{3\}/);
});

test('code keeps its dollar signs, and tables and lists render', () => {
  assert.match(html('```bash\necho $HOME $PATH\n```'), /echo \$HOME \$PATH/);
  const out = html('| a | b |\n|---|---|\n| $x_1$ | -4.22% |\n\n- one\n- two');
  assert.match(out, /<table>/);
  assert.match(out, /-4\.22%/);
  assert.match(out, /<li>one<\/li>/);
});

test('citations become buttons only for real sources', () => {
  const out = html('Fact [S1][S7].', ['S1']);
  assert.match(out, /data-source="S1"/);
  assert.doesNotMatch(out, /S7/);
});

test('untrusted markup cannot run or call out', () => {
  const out = html('<img src=x onerror=alert(1)> [a](javascript:alert(1)) ![p](http://evil/x) $\\href{javascript:alert(1)}{x}$');
  assert.doesNotMatch(out, /<img|href="javascript/);
});
