'use strict';

window.DeskChart = (() => {
  const axisDate = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short' });
  const axisHour = new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' });
  const pointDate = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeStyle: 'short' });
  const cleanup = new WeakMap();

  function plot(figure, spec) {
    const canvas = figure.querySelector('canvas'), value = figure.querySelector('.plot-value');
    const points = spec.points.filter(p => Number.isFinite(p[0]) && Number.isFinite(p[1])).sort((a, b) => a[0] - b[0]);
    if (points.length < 2) return () => {};
    const ctx = canvas.getContext('2d');
    let size, focused = -1;
    const x0 = points[0][0], x1 = Math.max(x0 + 1, points.at(-1)[0]);
    const xLabel = x1 - x0 < 86_400_000 ? axisHour : axisDate;
    let lo = 0, hi = 0;
    for (const [, n] of points) { lo = Math.min(lo, n); hi = Math.max(hi, n); }
    const margin = Math.max((hi - lo) * 0.09, spec.unit === 'money' ? 0.01 : 0.015);
    lo -= margin;
    hi += margin;
    const line = points.at(-1)[1] < 0 ? '#ffa0ad' : '#79dcca';
    const dateLabel = (t) => pointDate.format(t);

    function draw() {
      const { width, height } = canvas.getBoundingClientRect();
      if (!width || !height) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 3);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.font = '11px Inter, system-ui, sans-serif';
      const divide = width < 420 ? 3 : 4;
      const axis = [...Array(divide + 1)].map((_, i) => hi - i * (hi - lo) / divide);
      const left = Math.max(48, ...axis.map(n => ctx.measureText(spec.axis(n)).width + 10));
      const right = width - 7, top = 10, bottom = height - 24;
      const tx = t => left + (right - left) * ((t - x0) / (x1 - x0));
      const ty = n => bottom - (bottom - top) * ((n - lo) / (hi - lo));
      size = { left, right, tx, ty };

      ctx.textAlign = 'right';
      ctx.textBaseline = 'middle';
      for (const n of axis) {
        const y = ty(n);
        ctx.strokeStyle = '#35465c';
        ctx.beginPath();
        ctx.moveTo(left, y);
        ctx.lineTo(right, y);
        ctx.stroke();
        ctx.fillStyle = '#aabbd0';
        ctx.fillText(spec.axis(n), left - 8, y);
      }
      ctx.textBaseline = 'alphabetic';
      ctx.textAlign = 'left';
      ctx.fillText(xLabel.format(x0), left, height - 3);
      ctx.textAlign = 'right';
      ctx.fillText(xLabel.format(points.at(-1)[0]), right, height - 3);
      ctx.strokeStyle = '#63758b';
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(left, ty(0));
      ctx.lineTo(right, ty(0));
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(tx(points[0][0]), ty(points[0][1]));
      for (let i = 1; i < points.length; i++) {
        const [t, n] = points[i];
        if (spec.stepped) ctx.lineTo(tx(t), ty(points[i - 1][1]));
        ctx.lineTo(tx(t), ty(n));
      }
      ctx.strokeStyle = line;
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.lineTo(tx(points.at(-1)[0]), bottom);
      ctx.lineTo(tx(points[0][0]), bottom);
      ctx.closePath();
      const area = ctx.createLinearGradient(0, top, 0, bottom);
      area.addColorStop(0, points.at(-1)[1] < 0 ? '#ff89952d' : '#70e7d53e');
      area.addColorStop(1, '#00000000');
      ctx.fillStyle = area;
      ctx.fill();

      const [t, n] = points[focused < 0 ? points.length - 1 : focused];
      if (focused >= 0) {
        ctx.strokeStyle = '#91a8c6';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(tx(t), top);
        ctx.lineTo(tx(t), bottom);
        ctx.stroke();
      }
      ctx.fillStyle = line;
      ctx.beginPath();
      ctx.arc(tx(t), ty(n), focused >= 0 ? 4 : 3, 0, 2 * Math.PI);
      ctx.fill();
      value.textContent = `${dateLabel(t)} · ${spec.format(n)}`;
    }

    function pointer(event) {
      if (!size) return;
      const x = event.clientX - canvas.getBoundingClientRect().left;
      const t = x0 + (x - size.left) / (size.right - size.left) * (x1 - x0);
      let a = 0, b = points.length - 1;
      while (a < b) {
        const m = (a + b) >>> 1;
        if (points[m][0] < t) a = m + 1;
        else b = m;
      }
      focused = a > 0 && t - points[a - 1][0] < points[a][0] - t ? a - 1 : a;
      draw();
    }
    canvas.addEventListener('pointermove', pointer);
    canvas.addEventListener('pointerdown', pointer);
    canvas.addEventListener('pointerleave', () => { focused = -1; draw(); });
    canvas.addEventListener('keydown', event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      if (event.key === 'Home') focused = 0;
      else if (event.key === 'End') focused = points.length - 1;
      else focused = Math.max(0, Math.min(points.length - 1, (focused < 0 ? points.length - 1 : focused) + (event.key === 'ArrowRight' ? 1 : -1)));
      draw();
    });
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    draw();
    return () => observer.disconnect();
  }

  function mount(root, plots) {
    for (const disconnect of cleanup.get(root) || []) disconnect();
    cleanup.set(root, [...root.querySelectorAll('[data-plot]')].map(el => plot(el, plots.get(el.dataset.plot))));
  }

  return { mount };
})();
