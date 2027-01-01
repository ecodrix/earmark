// Copy buttons and the clip on the start page. The page reads fine without this file.
for (const box of document.querySelectorAll('.code.has-copy')) {
  const button = document.createElement('button'), told = document.createElement('span');
  button.type = 'button';
  button.className = 'copy';
  button.textContent = 'Copy';
  button.setAttribute('aria-label', 'Copy ' + (box.dataset.what || 'the command'));
  told.className = 'skip';
  told.setAttribute('role', 'status');
  let wait;
  button.addEventListener('click', async () => {
    let word = 'Copied';
    try { await navigator.clipboard.writeText(box.querySelector('code').innerText.trim()); } catch { word = 'Copy failed'; }
    button.textContent = told.textContent = word;
    clearTimeout(wait);
    wait = setTimeout(() => { button.textContent = 'Copy'; told.textContent = ''; }, 2000);
  });
  box.append(button, told);
}

const play = document.querySelector('.play');
if (play) {
  const audio = play.querySelector('audio'), go = play.querySelector('.go'), seek = play.querySelector('input'), time = play.querySelector('.now');
  const takes = [...play.querySelectorAll('[data-take]')], spots = [...document.querySelectorAll('[data-from]')];
  const clock = (t) => Math.floor(t / 60) + ':' + String(Math.floor(t % 60)).padStart(2, '0');
  let take = 'before', until = null;
  const length = () => Number(play.querySelector(`svg[data-of="${take}"]`).dataset.long);

  const draw = () => {
    const t = audio.currentTime, all = length();
    play.querySelector(`svg[data-of="${take}"] .done`).setAttribute('width', 1000 * t / all);
    seek.value = t;
    seek.setAttribute('aria-valuetext', clock(t) + ' of ' + clock(all));
    time.textContent = clock(t) + ' of ' + clock(all);
    for (const s of spots) {
      const on = take === 'before' && !audio.paused && t >= s.dataset.from - .05 && t < s.dataset.to;
      for (const e of [s, s.closest('li')]) if (e) e.toggleAttribute('data-on', on);
    }
    if (until !== null && t >= until) { until = null; audio.pause(); }
    if (!audio.paused) requestAnimationFrame(draw);
  };
  const start = (from, to = null) => {
    until = to;
    const jump = () => { if (from !== undefined) audio.currentTime = from; };
    if (audio.readyState) jump(); else audio.addEventListener('loadedmetadata', jump, { once: true });           // before that there is no place to go to
    audio.play().catch(() => {});
  };
  const change = (name) => {
    audio.pause();
    take = name;
    audio.src = 'audio/clip' + (name === 'after' ? '-repaired' : '') + '.mp3';
    seek.max = length();
    for (const b of takes) b.setAttribute('aria-pressed', b.dataset.take === name);
    for (const e of document.querySelectorAll('[data-of]')) e.toggleAttribute('hidden', e.dataset.of !== name);           // an SVG has no .hidden
    draw();
  };
  go.addEventListener('click', () => { audio.paused ? start() : audio.pause(); });
  seek.addEventListener('input', () => { until = null; audio.currentTime = seek.value; draw(); });
  for (const b of takes) b.addEventListener('click', () => { if (b.dataset.take !== take) change(b.dataset.take); });
  for (const s of spots) s.addEventListener('click', () => {
    if (take !== 'before') change('before');
    start(Math.max(0, s.dataset.from - 1), Number(s.dataset.to) + .6);
  });
  for (const name of ['play', 'pause', 'ended', 'seeked']) audio.addEventListener(name, () => {
    go.toggleAttribute('data-on', !audio.paused);
    go.setAttribute('aria-label', audio.paused ? 'Play the clip' : 'Pause');
    draw();
  });
  draw();
}
