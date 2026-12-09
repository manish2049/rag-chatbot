/* A hidden title card. It overlays the page, so nothing underneath is reset. */
(() => {
  const reveal = document.querySelector('#reveal');
  const name = document.querySelector('#revealName');
  // One span per letter for the staggered reveal; words stay together when wrapping.
  let index = 0;
  const words = name.textContent.split(' ').map(word => {
    const group = document.createElement('span');
    group.className = 'reveal-word';
    group.setAttribute('aria-hidden', 'true');
    for (const letter of word) {
      const span = document.createElement('span');
      span.textContent = letter;
      span.style.setProperty('--i', index++);
      group.appendChild(span);
    }
    return group;
  });
  name.replaceChildren(...words.flatMap((word, i) => i ? [' ', word] : [word]));
  let scroll = 0;
  document.querySelector('#slide').addEventListener('click', () => {
    scroll = window.scrollY;
    reveal.showModal();  // ESC closes a modal dialog natively
  });
  document.querySelector('#revealClose').addEventListener('click', () => reveal.close());
  reveal.addEventListener('close', () => window.scrollTo({top: scroll, behavior: 'instant'}));
})();
