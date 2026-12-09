/* Turns an answer (Markdown + LaTeX + [S1] citations) into safe HTML. Also loaded by the Node tests. */
(function (root) {
  const MARK = '', END = '';
  const SYMBOLS = {times: '×', div: '÷', cdot: '·', pm: '±', approx: '≈', neq: '≠', le: '≤', leq: '≤', ge: '≥', geq: '≥',
    rightarrow: '→', to: '→', infty: '∞', degree: '°', alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', Delta: 'Δ',
    theta: 'θ', lambda: 'λ', mu: 'μ', pi: 'π', sigma: 'σ', Sigma: 'Σ', omega: 'ω'};

  const escapeHtml = text => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  // Readable text for an expression KaTeX cannot parse, so no delimiters or commands show.
  function texToPlain(tex) {
    let text = tex;
    for (let i = 0; i < 5; i++) {
      text = text.replace(/\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, '($1) / ($2)')
        .replace(/\\sqrt\s*\{([^{}]*)\}/g, '√($1)')
        .replace(/\\(?:text|mathrm|mathbf|mathit|operatorname)\s*\{([^{}]*)\}/g, '$1');
    }
    return text.replace(/\\([%$#&_{}])/g, '$1').replace(/\\([a-zA-Z]+)/g, (_, name) => SYMBOLS[name] || (/^(left|right|quad|qquad)$/.test(name) ? ' ' : name))
      .replace(/\\[,;:! ]/g, ' ').replace(/\\\\/g, '; ').replace(/\s+/g, ' ').trim();
  }

  function renderMath(tex, display, katex) {
    // In LaTeX "%" starts a comment and would silently delete the rest of a value.
    const source = tex.trim().replace(/(^|[^\\])([%#])/g, '$1\\$2').replace(/(^|[^\\])([%#])/g, '$1\\$2');
    try {
      return katex.renderToString(source, {displayMode: display, throwOnError: true, strict: 'ignore', trust: false, maxExpand: 500, maxSize: 20});
    } catch (error) {
      return `<span class="math-fallback">${escapeHtml(texToPlain(tex))}</span>`;
    }
  }

  // "$5 to $10" is money; "$x^2$" and "$ \frac{1}{2} $" are math.
  function isMath(body, after) {
    if (!body.trim() || body.length > 400) return false;
    const spaced = /^\s|\s$/.test(body);
    if (/\\[a-zA-Z]+/.test(body)) return !(/^\s*\d/.test(body) && /\s$/.test(body) && !/^\s/.test(body));
    if (/\b[a-zA-Z]{3,}\s+[a-zA-Z]{2,}\b/.test(body)) return false;
    if (spaced) return /^\s/.test(body) && /\s$/.test(body) && /[=^]/.test(body);
    return !/\d/.test(after);
  }

  function findClosing(text, from, close) {
    for (let i = from; i < text.length; i++) {
      if (text.startsWith(close, i)) return i;
      if (text[i] === '\\') i++;
    }
    return -1;
  }

  function braceGroup(text, from) {
    if (text[from] !== '{') return -1;
    for (let i = from, depth = 0; i < text.length && text[i] !== '\n'; i++) {
      if (text[i] === '{') depth++;
      else if (text[i] === '}' && --depth === 0) return i + 1;
    }
    return -1;
  }

  // Extracted notes write exponents as 10^23 and subscripts as H_2O, outside any LaTeX.
  function scriptAt(text, i) {
    const match = text.slice(i).match(/^([\^_])(?:\{([^{}\n]{1,12})\}|(-?\d+))/);
    if (!match) return null;
    const before = text.slice(Math.max(0, i - 8), i);
    const fits = match[1] === '^' ? /[A-Za-z0-9)\]]$/.test(before) : /(^|[^A-Za-z0-9_])[A-Za-z]{1,2}$|\)$/.test(before);
    return fits ? Object.assign([match[0].length, match[1] === '^' ? 'sup' : 'sub', match[2] || match[3]]) : null;
  }

  // Replace math and citations with placeholders so Markdown cannot mangle "_", "*" or "\".
  function protect(text, store) {
    const keep = item => MARK + (store.push(item) - 1) + END;
    let out = '', i = 0;
    while (i < text.length) {
      const rest = text.slice(i);
      let match;
      if ((i === 0 || text[i - 1] === '\n') && (match = rest.match(/^[ \t]*```[ \t]*(\w*)[^\n]*\n([\s\S]*?)(?:\n[ \t]*```[ \t]*(?=\n|$)|$)/))) {
        out += /^(math|latex|tex|katex)$/i.test(match[1]) ? keep({math: match[2].replace(/^\s*(\$\$|\\\[)|(\$\$|\\\])\s*$/g, ''), display: true}) : match[0];
        i += match[0].length;
      } else if (text[i] === '`' && (match = rest.match(/^(`+)([\s\S]*?[^`])\1(?!`)/))) {
        const inner = match[2].trim().match(/^(?:\$\$?([^$]+)\$\$?|\\\(([\s\S]+)\\\))$/);
        const tex = inner && (inner[1] || inner[2]);
        out += tex && /\\[a-zA-Z]+|[\^_]/.test(tex) ? keep({math: tex, display: false}) : match[0];
        i += match[0].length;
      } else if (/^[\^_]/.test(rest) && (match = scriptAt(text, i))) {
        out += keep({html: `<${match[1]}>${escapeHtml(match[2])}</${match[1]}>`});
        i += match[0];
      } else if ((match = rest.match(/^\[(S\d+)\]/))) {
        out += keep({cite: match[1]});
        i += match[0].length;
      } else if (rest.startsWith('$$') || rest.startsWith('\\[') || rest.startsWith('\\(')) {
        const open = rest.slice(0, 2), close = open === '$$' ? '$$' : open === '\\[' ? '\\]' : '\\)';
        const end = findClosing(text, i + 2, close);
        if (end < 0) { i += 2; continue; }  // an unpaired delimiter, e.g. in a cut-off answer
        out += keep({math: text.slice(i + 2, end), display: open !== '\\('});
        i = end + 2;
      } else if ((match = rest.match(/^\\begin\{(\w+\*?)\}[\s\S]*?\\end\{\1\}/))) {
        out += keep({math: match[0], display: true});
        i += match[0].length;
      } else if ((match = rest.match(/^\\(?:[dt]?frac|sqrt)(?:\[\w+\])?(?=\{)/))) {
        // A command written without delimiters.
        let end = braceGroup(text, i + match[0].length);
        if (end > 0 && match[0].includes('frac')) end = braceGroup(text, end);
        if (end < 0) { out += text[i++]; continue; }
        out += keep({math: text.slice(i, end), display: false});
        i = end;
      } else if ((match = rest.match(/^\\([a-zA-Z]+)/)) && SYMBOLS[match[1]]) {
        out += SYMBOLS[match[1]];
        i += match[0].length;
      } else if (text[i] === '\\' && i + 1 < text.length) {
        out += text.slice(i, i + 2);
        i += 2;
      } else if (text[i] === '$') {
        const end = findClosing(text, i + 1, '$');
        const body = end < 0 ? '' : text.slice(i + 1, end);
        if (end > 0 && !body.includes('\n') && isMath(body, text[end + 1] || '')) {
          out += keep({math: body, display: false});
          i = end + 1;
        } else {
          out += text[i++];
        }
      } else {
        out += text[i++];
      }
    }
    return out;
  }

  let parser;
  function markdown(markdownit) {
    if (!parser) {
      // Raw HTML stays escaped, and images are off so document text cannot make the browser call out.
      parser = markdownit({html: false, breaks: true, linkify: false}).disable('image');
      parser.renderer.rules.table_open = () => '<div class="table-scroll"><table>';
      parser.renderer.rules.table_close = () => '</table></div>';
      parser.renderer.rules.link_open = (tokens, index, options, env, self) => {
        tokens[index].attrSet('target', '_blank');
        tokens[index].attrSet('rel', 'noopener noreferrer');
        return self.renderToken(tokens, index, options);
      };
    }
    return parser;
  }

  function render(text, libs, sourceIds = []) {
    const store = [];
    const prepared = protect(String(text).replace(/[]/g, ''), store);
    return markdown(libs.markdownit).render(prepared).replace(/(\d+)/g, (_, index) => {
      const item = store[Number(index)];
      if (item.html) return item.html;
      if (item.cite) {
        const number = item.cite.slice(1);
        return sourceIds.includes(item.cite)
          ? `<button type="button" class="cite" data-source="${item.cite}" aria-label="Show source ${number}">${number}</button>` : '';
      }
      return renderMath(item.math, item.display, libs.katex);
    });
  }

  const api = {render, texToPlain};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.NotewiseRender = api;
})(this);
