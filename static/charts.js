/* High-DPI HTML5 Canvas charts for VNQuantBot (zero external CDN dependencies). */

(function (global) {
  const OVERLAY_COLORS = ["#38bdf8", "#f5b041", "#a3e635", "#fb7185"];

  function setupCanvas(canvas) {
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(100, Math.floor(rect.width));
    const h = Math.max(80, Math.floor(rect.height));
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w, h };
  }

  function fmtPrice(v) {
    return Number(v || 0).toLocaleString("vi-VN", { maximumFractionDigits: 0 });
  }

  function fmtShortVnd(v) {
    const abs = Math.abs(v);
    if (abs >= 1e9) return (v / 1e9).toFixed(2) + " tỷ";
    if (abs >= 1e6) return (v / 1e6).toFixed(1) + " tr";
    if (abs >= 1e3) return (v / 1e3).toFixed(0) + "k";
    return String(Math.round(v));
  }

  function drawCandlestickChart(canvas, bars, overlays, markers, hoverIdx) {
    if (!canvas || !bars || !bars.length) return;
    const { ctx, w, h } = setupCanvas(canvas);
    ctx.clearRect(0, 0, w, h);

    const pad = { top: 16, right: 72, bottom: 26, left: 10 };
    const cw = w - pad.left - pad.right;
    const ch = h - pad.top - pad.bottom;
    const priceH = ch * 0.78;
    const volTop = pad.top + priceH + 8;
    const volH = ch - priceH - 8;

    let minP = Infinity;
    let maxP = -Infinity;
    let maxVol = 1;
    bars.forEach((b) => {
      if (b.low < minP) minP = b.low;
      if (b.high > maxP) maxP = b.high;
      if (b.volume > maxVol) maxVol = b.volume;
    });

    if (overlays) {
      Object.values(overlays).forEach((arr) => {
        arr.forEach((val) => {
          if (val !== null && val !== undefined) {
            if (val < minP) minP = val;
            if (val > maxP) maxP = val;
          }
        });
      });
    }

    const range = Math.max(maxP - minP, minP * 0.02, 100);
    minP -= range * 0.06;
    maxP += range * 0.06;
    const toY = (p) => pad.top + ((maxP - p) / (maxP - minP)) * priceH;
    const step = cw / bars.length;
    const toX = (i) => pad.left + (i + 0.5) * step;
    const bodyW = Math.max(1.5, Math.min(8, step * 0.65));

    // Horizontal grid & price labels
    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    ctx.lineWidth = 1;
    ctx.fillStyle = "#7c8ba1";
    ctx.font = "11px sans-serif";
    ctx.textAlign = "left";
    const gridSteps = 5;
    for (let g = 0; g <= gridSteps; g++) {
      const y = pad.top + (priceH * g) / gridSteps;
      const priceVal = maxP - ((maxP - minP) * g) / gridSteps;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillText(fmtPrice(priceVal), w - pad.right + 6, y + 4);
    }

    // X-axis date ticks
    const dateStep = Math.max(1, Math.floor(bars.length / 6));
    for (let i = 0; i < bars.length; i += dateStep) {
      const x = toX(i);
      ctx.textAlign = i === 0 ? "left" : "center";
      ctx.fillText(bars[i].date.slice(2), i === 0 ? pad.left : x, h - 7);
    }

    // Volume bars
    bars.forEach((b, i) => {
      const x = toX(i);
      const vh = (b.volume / maxVol) * volH;
      const isUp = b.close >= b.open;
      ctx.fillStyle = isUp ? "rgba(22,199,132,0.28)" : "rgba(234,57,67,0.28)";
      ctx.fillRect(x - bodyW / 2, volTop + volH - vh, bodyW, vh);
    });

    // Candlesticks
    bars.forEach((b, i) => {
      const x = toX(i);
      const isUp = b.close >= b.open;
      const color = isUp ? "#16c784" : "#ea3943";
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1;

      ctx.beginPath();
      ctx.moveTo(x, toY(b.high));
      ctx.lineTo(x, toY(b.low));
      ctx.stroke();

      const yOpen = toY(b.open);
      const yClose = toY(b.close);
      const top = Math.min(yOpen, yClose);
      const height = Math.max(1.2, Math.abs(yClose - yOpen));
      ctx.fillRect(x - bodyW / 2, top, bodyW, height);
    });

    // Indicator Overlays
    if (overlays) {
      Object.entries(overlays).forEach(([, arr], idx) => {
        ctx.strokeStyle = OVERLAY_COLORS[idx % OVERLAY_COLORS.length];
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        let started = false;
        arr.forEach((val, i) => {
          if (val === null || val === undefined) return;
          const x = toX(i);
          const y = toY(val);
          if (!started) {
            ctx.moveTo(x, y);
            started = true;
          } else {
            ctx.lineTo(x, y);
          }
        });
        ctx.stroke();
      });
    }

    // Buy/Sell markers
    if (markers) {
      markers.forEach((m) => {
        const i = m.index;
        if (i < 0 || i >= bars.length) return;
        const x = toX(i);
        const b = bars[i];
        if (m.type === "BUY") {
          const y = toY(b.low) + 12;
          ctx.fillStyle = "#16c784";
          ctx.beginPath();
          ctx.moveTo(x, y - 8);
          ctx.lineTo(x - 5.5, y + 2);
          ctx.lineTo(x + 5.5, y + 2);
          ctx.closePath();
          ctx.fill();
        } else {
          const y = toY(b.high) - 12;
          ctx.fillStyle = "#ea3943";
          ctx.beginPath();
          ctx.moveTo(x, y + 8);
          ctx.lineTo(x - 5.5, y - 2);
          ctx.lineTo(x + 5.5, y - 2);
          ctx.closePath();
          ctx.fill();
        }
      });
    }

    // Hover crosshair
    if (typeof hoverIdx === "number" && hoverIdx >= 0 && hoverIdx < bars.length) {
      const x = toX(hoverIdx);
      const y = toY(bars[hoverIdx].close);
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = "rgba(148,163,184,0.5)";
      ctx.beginPath();
      ctx.moveTo(x, pad.top);
      ctx.lineTo(x, h - pad.bottom);
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.restore();
    }

    return { pad, step, cw, ch };
  }

  function drawSubchart(canvas, subchart, count) {
    if (!canvas || !subchart || !subchart.series || !count) return;
    const { ctx, w, h } = setupCanvas(canvas);
    ctx.clearRect(0, 0, w, h);

    const pad = { top: 18, right: 72, bottom: 14, left: 10 };
    const cw = w - pad.left - pad.right;
    const ch = h - pad.top - pad.bottom;

    let minV = subchart.type === "rsi" ? 0 : Infinity;
    let maxV = subchart.type === "rsi" ? 100 : -Infinity;
    if (subchart.type !== "rsi") {
      Object.values(subchart.series).forEach((arr) => {
        arr.forEach((v) => {
          if (v !== null && v !== undefined) {
            if (v < minV) minV = v;
            if (v > maxV) maxV = v;
          }
        });
      });
      if (!isFinite(minV) || !isFinite(maxV)) {
        minV = -1;
        maxV = 1;
      }
      const padV = (maxV - minV) * 0.1 || 1;
      minV -= padV;
      maxV += padV;
    }

    const toY = (v) => pad.top + ((maxV - v) / (maxV - minV)) * ch;
    const step = cw / count;
    const toX = (i) => pad.left + (i + 0.5) * step;

    // Level lines
    ctx.save();
    ctx.setLineDash([3, 3]);
    ctx.strokeStyle = "rgba(255,255,255,0.14)";
    ctx.fillStyle = "#7c8ba1";
    ctx.font = "10px sans-serif";
    (subchart.levels || []).forEach((lvl) => {
      const y = toY(lvl);
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillText(String(lvl), w - pad.right + 6, y + 3);
    });
    ctx.restore();

    const hist = subchart.series.Hist;
    if (hist) {
      const zeroY = toY(0);
      const bw = Math.max(1.5, step * 0.6);
      hist.forEach((v, i) => {
        if (v === null || v === undefined) return;
        const x = toX(i);
        const y = toY(v);
        ctx.fillStyle = v >= 0 ? "rgba(22,199,132,0.45)" : "rgba(234,57,67,0.45)";
        ctx.fillRect(x - bw / 2, Math.min(zeroY, y), bw, Math.max(1, Math.abs(zeroY - y)));
      });
    }

    let cIdx = 0;
    Object.entries(subchart.series).forEach(([name, arr]) => {
      if (name === "Hist") return;
      ctx.strokeStyle = OVERLAY_COLORS[cIdx % OVERLAY_COLORS.length];
      cIdx++;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      let started = false;
      arr.forEach((v, i) => {
        if (v === null || v === undefined) return;
        const x = toX(i);
        const y = toY(v);
        if (!started) {
          ctx.moveTo(x, y);
          started = true;
        } else {
          ctx.lineTo(x, y);
        }
      });
      ctx.stroke();
    });
  }

  function drawEquityChart(canvas, curve) {
    if (!canvas || !curve || !curve.length) return;
    const { ctx, w, h } = setupCanvas(canvas);
    ctx.clearRect(0, 0, w, h);

    const pad = { top: 14, right: 64, bottom: 24, left: 10 };
    const cw = w - pad.left - pad.right;
    const ch = h - pad.top - pad.bottom;

    let minV = Infinity;
    let maxV = -Infinity;
    curve.forEach((pt) => {
      minV = Math.min(minV, pt.equity, pt.buy_hold);
      maxV = Math.max(maxV, pt.equity, pt.buy_hold);
    });
    const span = Math.max(maxV - minV, minV * 0.02, 1000);
    minV -= span * 0.08;
    maxV += span * 0.08;

    const toY = (v) => pad.top + ((maxV - v) / (maxV - minV)) * ch;
    const toX = (i) => pad.left + (i / Math.max(1, curve.length - 1)) * cw;

    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    ctx.fillStyle = "#7c8ba1";
    ctx.font = "11px sans-serif";
    ctx.textAlign = "left";
    for (let g = 0; g <= 4; g++) {
      const y = pad.top + (ch * g) / 4;
      const val = maxV - ((maxV - minV) * g) / 4;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillText(fmtShortVnd(val), w - pad.right + 6, y + 4);
    }

    // Buy & Hold line
    ctx.strokeStyle = "#64748b";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    curve.forEach((pt, i) => {
      const x = toX(i);
      const y = toY(pt.buy_hold);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    // Strategy equity line
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    ctx.beginPath();
    curve.forEach((pt, i) => {
      const x = toX(i);
      const y = toY(pt.equity);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    // Area under strategy curve
    ctx.lineTo(toX(curve.length - 1), pad.top + ch);
    ctx.lineTo(toX(0), pad.top + ch);
    ctx.closePath();
    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + ch);
    grad.addColorStop(0, "rgba(56,189,248,0.22)");
    grad.addColorStop(1, "rgba(56,189,248,0.01)");
    ctx.fillStyle = grad;
    ctx.fill();

    // Dates
    ctx.fillStyle = "#7c8ba1";
    const step = Math.max(1, Math.floor(curve.length / 4));
    for (let i = 0; i < curve.length; i += step) {
      ctx.textAlign = i === 0 ? "left" : "center";
      ctx.fillText(curve[i].date.slice(2), i === 0 ? pad.left : toX(i), h - 6);
    }
  }

  function drawDrawdownChart(canvas, curve) {
    if (!canvas || !curve || !curve.length) return;
    const { ctx, w, h } = setupCanvas(canvas);
    ctx.clearRect(0, 0, w, h);

    const pad = { top: 14, right: 56, bottom: 24, left: 10 };
    const cw = w - pad.left - pad.right;
    const ch = h - pad.top - pad.bottom;

    let minDD = 0;
    curve.forEach((pt) => {
      if (pt.drawdown < minDD) minDD = pt.drawdown;
    });
    minDD = Math.min(minDD * 1.15, -2);

    const toY = (v) => pad.top + (v / minDD) * ch;
    const toX = (i) => pad.left + (i / Math.max(1, curve.length - 1)) * cw;

    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    ctx.fillStyle = "#7c8ba1";
    ctx.font = "11px sans-serif";
    ctx.textAlign = "left";
    for (let g = 0; g <= 3; g++) {
      const y = pad.top + (ch * g) / 3;
      const val = (minDD * g) / 3;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillText(val.toFixed(1) + "%", w - pad.right + 6, y + 4);
    }

    ctx.strokeStyle = "#ea3943";
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    curve.forEach((pt, i) => {
      const x = toX(i);
      const y = toY(pt.drawdown);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    ctx.lineTo(toX(curve.length - 1), pad.top);
    ctx.lineTo(toX(0), pad.top);
    ctx.closePath();
    ctx.fillStyle = "rgba(234,57,67,0.18)";
    ctx.fill();

    ctx.fillStyle = "#7c8ba1";
    const step = Math.max(1, Math.floor(curve.length / 4));
    for (let i = 0; i < curve.length; i += step) {
      ctx.textAlign = i === 0 ? "left" : "center";
      ctx.fillText(curve[i].date.slice(2), i === 0 ? pad.left : toX(i), h - 6);
    }
  }

  global.VNCharts = {
    drawCandlestickChart,
    drawSubchart,
    drawEquityChart,
    drawDrawdownChart,
    OVERLAY_COLORS,
  };
})(window);
