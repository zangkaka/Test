/* Frontend controller for VNQuantBot */

const state = {
  symbols: [],
  strategies: [],
  lastBacktest: null,
  hoverIdx: -1,
};

const $ = (id) => document.getElementById(id);

function fmtVnd(v) {
  return Math.round(Number(v || 0)).toLocaleString("vi-VN") + " ₫";
}

function fmtNum(v) {
  return Math.round(Number(v || 0)).toLocaleString("vi-VN");
}

function fmtPct(v) {
  const n = Number(v || 0);
  return (n > 0 ? "+" : "") + n.toFixed(2) + "%";
}

function clsSign(v) {
  return Number(v || 0) >= 0 ? "pos" : "neg";
}

function showToast(msg, isErr = false) {
  const el = $("toast");
  el.textContent = msg;
  el.style.borderColor = isErr ? "rgba(234,57,67,0.55)" : "rgba(56,189,248,0.45)";
  el.classList.add("show");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.remove("show"), 3200);
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    let errMsg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data.detail) errMsg = data.detail;
    } catch (_) {}
    throw new Error(errMsg);
  }
  return res.json();
}

function populateSelects() {
  const symOpts = state.symbols
    .map((s) => `<option value="${s.symbol}">${s.symbol} · ${s.name} (${s.exchange})</option>`)
    .join("");
  ["bt-symbol", "cmp-symbol", "val-symbol", "bot-symbol", "ord-symbol"].forEach((id) => {
    $(id).innerHTML = symOpts;
  });
  $("bt-symbol").value = "FPT";
  $("cmp-symbol").value = "FPT";
  $("val-symbol").value = "FPT";
  $("bot-symbol").value = "FPT";
  $("ord-symbol").value = "FPT";
  $("game-symbol").innerHTML = `<option value="RANDOM" selected>Ngẫu nhiên (Thử thách)</option>` + symOpts;

  const stratOpts = state.strategies
    .map((st) => `<option value="${st.id}">${st.name}</option>`)
    .join("");
  $("bt-strategy").innerHTML = stratOpts;
  $("val-strategy").innerHTML = stratOpts;
  $("bot-strategy").innerHTML = stratOpts;
  renderStrategyParams();
}

function renderStrategyParams() {
  const sid = $("bt-strategy").value;
  const strat = state.strategies.find((s) => s.id === sid);
  if (!strat) return;
  $("bt-strategy-desc").textContent = strat.description;
  $("bt-dynamic-params").innerHTML = strat.params
    .map(
      (p) => `
      <div class="field">
        <label for="param-${p.key}">${p.label}</label>
        <input id="param-${p.key}" data-param-key="${p.key}" type="number"
               value="${p.default}" min="${p.min}" max="${p.max}" step="${p.step}" />
      </div>`
    )
    .join("");
}

function readStrategyParams() {
  const params = {};
  document.querySelectorAll("#bt-dynamic-params input[data-param-key]").forEach((inp) => {
    params[inp.dataset.paramKey] = parseFloat(inp.value);
  });
  return params;
}

async function runBacktest() {
  const btn = $("btn-run-backtest");
  btn.disabled = true;
  btn.textContent = "Đang chạy...";
  try {
    const payload = {
      symbol: $("bt-symbol").value,
      strategy_id: $("bt-strategy").value,
      params: readStrategyParams(),
      num_bars: parseInt($("bt-bars").value, 10),
      data_source: $("bt-source").value,
      initial_capital: parseFloat($("bt-capital").value),
      buy_fee_pct: parseFloat($("bt-fee").value) / 100.0,
      sell_fee_pct: parseFloat($("bt-fee").value) / 100.0,
      sell_tax_pct: $("bt-limits").checked ? 0.001 : 0.0,
      settlement_days: parseInt($("bt-settlement").value, 10),
      stop_loss_pct: parseFloat($("bt-sl").value) / 100.0,
      take_profit_pct: parseFloat($("bt-tp").value) / 100.0,
      position_size_pct: parseFloat($("bt-size").value) / 100.0,
      enforce_price_limits: $("bt-limits").checked,
      execution_mode: $("bt-exec").value,
      sizing_mode: $("bt-sizing").value,
      risk_per_trade_pct: parseFloat($("bt-risk").value) / 100.0,
    };
    const data = await api("/api/backtest", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    state.lastBacktest = data;
    state.hoverIdx = -1;
    renderBacktest(data);
  } catch (err) {
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Chạy Backtest";
  }
}

function renderBacktest(data) {
  const m = data.metrics;
  const srcLabel = data.data_source === "live_dnse" ? "DNSE Live API" : "Mô phỏng chuẩn VN";
  $("data-source-pill").textContent = `Dữ liệu: ${srcLabel}`;

  $("kpi-return").textContent = fmtPct(m.total_return_pct);
  $("kpi-return").className = `kpi-val ${clsSign(m.total_return_pct)}`;
  $("kpi-profit-vnd").textContent = `${m.net_profit >= 0 ? "+" : ""}${fmtVnd(m.net_profit)}`;

  $("kpi-alpha").textContent = fmtPct(m.alpha_pct);
  $("kpi-alpha").className = `kpi-val ${clsSign(m.alpha_pct)}`;
  $("kpi-bh").textContent = `Buy & Hold: ${fmtPct(m.buy_hold_return_pct)}`;

  $("kpi-dd").textContent = `${m.max_drawdown_pct.toFixed(2)}%`;
  $("kpi-dd").className = "kpi-val neg";
  $("kpi-cagr").textContent = `CAGR: ${fmtPct(m.cagr_pct)}`;

  $("kpi-sharpe").textContent = m.sharpe_ratio.toFixed(2);
  $("kpi-sharpe").className = `kpi-val ${m.sharpe_ratio >= 1 ? "pos" : m.sharpe_ratio >= 0 ? "" : "neg"}`;
  $("kpi-fees").textContent = `Phí & thuế: ${fmtVnd(m.total_fees_taxes)}`;

  $("kpi-winrate").textContent = `${m.win_rate_pct.toFixed(1)}%`;
  $("kpi-trades").textContent = `${m.winning_trades} thắng / ${m.losing_trades} thua (${m.total_trades} lệnh)`;

  $("chart-symbol-title").textContent = `${data.symbol} · ${data.info.name} (${data.info.exchange})`;

  const legendItems = Object.keys(data.overlays || {}).map(
    (name, idx) =>
      `<span><i class="dot" style="background:${VNCharts.OVERLAY_COLORS[idx % VNCharts.OVERLAY_COLORS.length]}"></i>${name}</span>`
  );
  legendItems.push(`<span><i class="dot" style="background:#16c784"></i>MUA</span>`);
  legendItems.push(`<span><i class="dot" style="background:#ea3943"></i>BÁN</span>`);
  $("chart-legend").innerHTML = legendItems.join("");

  drawAllCharts();

  // Open position hint
  if (data.open_position) {
    const op = data.open_position;
    $("open-pos-note").textContent =
      `Đang giữ: ${fmtNum(op.shares)} CP @ ${fmtNum(op.entry_price)} (${fmtPct(op.unrealized_pct)})${op.t_plus_locked ? " · Khóa T+" : ""}`;
  } else {
    $("open-pos-note").textContent = `Không có vị thế mở · Nắm giữ TB: ${m.avg_holding_days} phiên`;
  }

  const tbody = $("trades-tbody");
  if (!data.trades.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-cell">Không phát sinh giao dịch đã đóng với bộ tham số này.</td></tr>`;
    return;
  }
  tbody.innerHTML = data.trades
    .slice()
    .reverse()
    .map(
      (t) => `
      <tr>
        <td>${t.entry_date}</td>
        <td>${t.exit_date}</td>
        <td class="num">${fmtNum(t.shares)}</td>
        <td class="num">${fmtNum(t.entry_price)}</td>
        <td class="num">${fmtNum(t.exit_price)}</td>
        <td class="num">${t.holding_days}d</td>
        <td class="num">${fmtNum(t.fees_taxes)}</td>
        <td class="num ${clsSign(t.pnl)}">${t.pnl >= 0 ? "+" : ""}${fmtNum(t.pnl)} (${fmtPct(t.pnl_pct)})</td>
        <td>${t.exit_reason}</td>
      </tr>`
    )
    .join("");
}

function drawAllCharts() {
  const data = state.lastBacktest;
  if (!data) return;
  VNCharts.drawCandlestickChart($("candle-canvas"), data.bars, data.overlays, data.markers, state.hoverIdx);

  const subWrap = $("subchart-wrap");
  if (data.subchart && data.subchart.series) {
    subWrap.classList.remove("hidden");
    $("subchart-label").textContent = data.subchart.label || "";
    VNCharts.drawSubchart($("subchart-canvas"), data.subchart, data.bars.length);
  } else {
    subWrap.classList.add("hidden");
  }
  VNCharts.drawEquityChart($("equity-canvas"), data.equity_curve);
  VNCharts.drawDrawdownChart($("drawdown-canvas"), data.equity_curve);
}

function bindChartHover() {
  const canvas = $("candle-canvas");
  canvas.addEventListener("mousemove", (e) => {
    const data = state.lastBacktest;
    if (!data || !data.bars.length) return;
    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const padLeft = 10;
    const cw = rect.width - padLeft - 72;
    const idx = Math.floor(((x - padLeft) / cw) * data.bars.length);
    if (idx >= 0 && idx < data.bars.length) {
      state.hoverIdx = idx;
      const b = data.bars[idx];
      $("chart-ohlc-readout").textContent =
        `${b.date} · O ${fmtNum(b.open)}  H ${fmtNum(b.high)}  L ${fmtNum(b.low)}  C ${fmtNum(b.close)}  Vol ${fmtNum(b.volume)}`;
      VNCharts.drawCandlestickChart(canvas, data.bars, data.overlays, data.markers, idx);
    }
  });
  canvas.addEventListener("mouseleave", () => {
    state.hoverIdx = -1;
    $("chart-ohlc-readout").textContent = "Di chuột lên biểu đồ để xem chi tiết";
    if (state.lastBacktest) {
      VNCharts.drawCandlestickChart(canvas, state.lastBacktest.bars, state.lastBacktest.overlays, state.lastBacktest.markers, -1);
    }
  });
}

async function runCompare() {
  const btn = $("btn-run-compare");
  btn.disabled = true;
  btn.textContent = "Đang so sánh...";
  try {
    const data = await api("/api/compare", {
      method: "POST",
      body: JSON.stringify({
        symbol: $("cmp-symbol").value,
        num_bars: parseInt($("cmp-bars").value, 10),
        initial_capital: parseFloat($("cmp-capital").value),
        data_source: "auto",
      }),
    });
    const src = data.data_source === "live_dnse" ? "DNSE Live" : "Mô phỏng chuẩn VN";
    $("cmp-meta").textContent = `${data.symbol} (${data.info.exchange}) · ${src} · T+2 · Lô 100 · Phí 0.15% · Thuế bán 0.1%`;
    $("compare-tbody").innerHTML = data.ranking
      .map((row, idx) => {
        const m = row.metrics;
        return `
        <tr>
          <td>${idx + 1}</td>
          <td><strong>${row.name}</strong></td>
          <td class="num ${clsSign(m.total_return_pct)}">${fmtPct(m.total_return_pct)}</td>
          <td class="num ${clsSign(m.alpha_pct)}">${fmtPct(m.alpha_pct)}</td>
          <td class="num">${fmtPct(m.cagr_pct)}</td>
          <td class="num neg">${m.max_drawdown_pct.toFixed(2)}%</td>
          <td class="num">${m.sharpe_ratio.toFixed(2)}</td>
          <td class="num">${m.win_rate_pct.toFixed(1)}%</td>
          <td class="num">${m.profit_factor.toFixed(2)}</td>
          <td class="num">${m.total_trades}</td>
        </tr>`;
      })
      .join("");
  } catch (err) {
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "So sánh tất cả chiến lược";
  }
}

async function loadBotState() {
  try {
    const st = await api("/api/bot/state");
    renderBotState(st);
  } catch (err) {
    showToast(err.message, true);
  }
}

function renderBotState(st) {
  $("bot-nav").textContent = fmtVnd(st.total_equity);
  $("bot-ret").textContent = `Hiệu suất: ${fmtPct(st.total_return_pct)}`;
  $("bot-ret").className = `kpi-sub ${clsSign(st.total_return_pct)}`;
  $("bot-cash").textContent = fmtVnd(st.cash);
  $("bot-mv").textContent = fmtVnd(st.market_value);
  $("bot-pos-count").textContent = `${st.positions.length} mã nắm giữ`;

  const pill = $("bot-status-pill");
  pill.textContent = st.is_running ? "Bot: Đang chạy" : "Bot: Tạm dừng";
  pill.className = `bot-badge ${st.is_running ? "on" : "off"}`;
  $("btn-bot-toggle").textContent = st.is_running ? "Tạm dừng" : "Bật Bot";

  if (st.config) {
    $("bot-symbol").value = st.config.symbol;
    $("bot-strategy").value = st.config.strategy_id;
    $("bot-alloc").value = Math.round(st.config.allocation_pct * 100);
    $("bot-sl").value = +(st.config.stop_loss_pct * 100).toFixed(1);
    $("bot-tp").value = +(st.config.take_profit_pct * 100).toFixed(1);
  }

  if (st.last_scan) {
    $("bot-last-scan").textContent = st.last_scan.detail;
  }

  if (st.risk_status) {
    const rs = st.risk_status;
    const cbBadge = $("cb-status-badge");
    cbBadge.textContent = rs.circuit_breaker_tripped ? "ĐÃ NGẮT MẠCH" : "BÌNH THƯỜNG";
    cbBadge.className = `tag ${rs.circuit_breaker_tripped ? "sell" : "buy"}`;
    $("cb-status-note").textContent = rs.circuit_breaker_tripped
      ? rs.circuit_breaker_reason
      : `Drawdown: ${rs.drawdown_pct.toFixed(2)}% (Đỉnh ${fmtVnd(rs.peak_equity)}) · Tiền mặt: ${rs.cash_ratio_pct.toFixed(1)}%`;
    $("risk-dd").value = Math.round(rs.max_drawdown_limit_pct * 100);
    $("risk-single").value = Math.round(rs.max_single_alloc_pct * 100);
    $("risk-cash").value = Math.round(rs.min_cash_reserve_pct * 100);
  }

  const posBody = $("bot-positions-tbody");
  if (!st.positions.length) {
    posBody.innerHTML = `<tr><td colspan="7" class="empty-cell">Chưa có cổ phiếu nào trong danh mục.</td></tr>`;
  } else {
    posBody.innerHTML = st.positions
      .map(
        (p) => `
        <tr>
          <td><strong>${p.symbol}</strong></td>
          <td class="num">${fmtNum(p.shares)}</td>
          <td class="num">${fmtNum(p.avg_price)}</td>
          <td class="num">${fmtNum(p.current_price)}</td>
          <td class="num">${fmtNum(p.market_value)}</td>
          <td class="num ${clsSign(p.unrealized_pnl)}">${p.unrealized_pnl >= 0 ? "+" : ""}${fmtNum(p.unrealized_pnl)} (${fmtPct(p.unrealized_pct)})</td>
          <td>${p.t_plus_remaining > 0 ? `<span class="tag lock">Chờ về T+${p.t_plus_remaining}</span>` : `<span class="tag buy">T+0 Sẵn sàng</span>`}</td>
        </tr>`
      )
      .join("");
  }

  const ordBody = $("bot-orders-tbody");
  if (!st.orders.length) {
    ordBody.innerHTML = `<tr><td colspan="6" class="empty-cell">Chưa có lệnh nào được khớp.</td></tr>`;
  } else {
    ordBody.innerHTML = st.orders
      .map(
        (o) => `
        <tr>
          <td>${o.created_at.slice(5)}</td>
          <td><strong>${o.symbol}</strong></td>
          <td><span class="tag ${o.side === "BUY" ? "buy" : "sell"}">${o.side === "BUY" ? "MUA" : "BÁN"}</span></td>
          <td class="num">${fmtNum(o.shares)}</td>
          <td class="num">${fmtNum(o.price)}</td>
          <td>${o.reason}</td>
        </tr>`
      )
      .join("");
  }

  $("bot-logs-list").innerHTML = st.logs
    .map(
      (l) => `
      <div class="log-item">
        <span class="log-time">${l.created_at.slice(11)}</span>
        <span>${l.message}</span>
      </div>`
    )
    .join("");
}

function bindTabs() {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      document.querySelectorAll(".tab").forEach((b) => {
        b.classList.toggle("active", b === btn);
        b.setAttribute("aria-selected", b === btn ? "true" : "false");
      });
      document.querySelectorAll(".tab-panel").forEach((p) => {
        p.classList.toggle("active", p.id === `panel-${target}`);
      });
      if (target === "backtest") {
        setTimeout(drawAllCharts, 20);
      } else if (target === "compare") {
        runCompare();
      } else if (target === "validate") {
        runValidation();
      } else if (target === "score") {
        loadScores();
      } else if (target === "game") {
        if (!gameState) startGame();
        else setTimeout(() => VNCharts.drawCandlestickChart($("game-canvas"), gameState.visible_bars, gameState.overlays, gameState.markers, -1), 20);
      } else if (target === "bot") {
        loadBotState();
      }
    });
  });
}

let gameState = null;
let gameAutoTimer = null;

function stopGameAuto() {
  if (gameAutoTimer) {
    clearInterval(gameAutoTimer);
    gameAutoTimer = null;
    const btn = $("btn-game-auto");
    if (btn) btn.textContent = "Auto-Play";
  }
}

function renderGame(g) {
  gameState = g;
  $("game-nav").textContent = fmtVnd(g.nav);
  $("game-ret").textContent = `Lợi nhuận: ${fmtPct(g.total_return_pct)}`;
  $("game-ret").className = `kpi-sub ${clsSign(g.total_return_pct)}`;
  $("game-cash-val").textContent = fmtVnd(g.cash);
  $("game-dd").textContent = `Max DD: ${g.max_drawdown_pct.toFixed(2)}%`;

  if (g.position) {
    const p = g.position;
    $("game-pos-val").textContent = `${fmtNum(p.shares)} CP`;
    const lockTxt = p.t_plus_remaining > 0 ? `Chờ về T+${p.t_plus_remaining}` : "T+0 Sẵn sàng";
    $("game-pos-status").textContent = `${fmtPct(p.unrealized_pct)} · ${lockTxt}`;
    $("game-pos-status").className = `kpi-sub ${p.t_plus_remaining > 0 ? "warn" : clsSign(p.unrealized_pct)}`;
  } else {
    $("game-pos-val").textContent = "0 CP";
    $("game-pos-status").textContent = "Chưa có lệnh mở";
    $("game-pos-status").className = "kpi-sub";
  }

  $("game-step-val").textContent = `${g.step} / ${g.total_steps}`;
  $("game-date-val").textContent = g.current_date;

  let flagTxt = "";
  if (g.limit_flag === "CEILING") flagTxt = " · KỊCH TRẦN";
  else if (g.limit_flag === "FLOOR") flagTxt = " · KỊCH SÀN";
  $("game-chart-title").textContent = `${g.symbol} · ${g.info.name} (${g.info.exchange})${flagTxt}`;
  $("game-price-readout").textContent = `Giá đóng cửa phiên: ${fmtNum(g.current_price)} ₫ · Phí & Thuế: ${fmtVnd(g.total_fees_taxes)}`;

  VNCharts.drawCandlestickChart($("game-canvas"), g.visible_bars, g.overlays, g.markers, -1);

  const dis = g.finished;
  ["btn-game-buy", "btn-game-sell", "btn-game-next1", "btn-game-next5", "btn-game-auto", "btn-game-finish"].forEach((id) => {
    $(id).disabled = dis;
  });

  if (g.finished && g.summary) {
    stopGameAuto();
    const sm = g.summary;
    $("game-summary-card").classList.remove("hidden");
    const badge = $("game-badge");
    badge.textContent = sm.badge;
    badge.className = `tag ${sm.badge_level === "buy" ? "buy" : sm.badge_level === "sell" ? "sell" : "lock"}`;
    $("sum-user-ret").textContent = fmtPct(sm.user_return_pct);
    $("sum-user-ret").className = `kpi-val ${clsSign(sm.user_return_pct)}`;
    $("sum-bh-ret").textContent = fmtPct(sm.buy_hold_return_pct);
    $("sum-bh-ret").className = `kpi-val ${clsSign(sm.buy_hold_return_pct)}`;
    $("sum-bot-ret").textContent = fmtPct(sm.bot_return_pct);
    $("sum-bot-ret").className = `kpi-val ${clsSign(sm.bot_return_pct)}`;
    $("sum-stats").textContent = `${sm.total_trades} lệnh · ${sm.win_rate_pct.toFixed(0)}%`;
  } else {
    $("game-summary-card").classList.add("hidden");
  }

  const tbody = $("game-trades-tbody");
  if (!g.trades.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">Chưa có lệnh nào đóng trong ván này.</td></tr>`;
  } else {
    tbody.innerHTML = g.trades
      .slice()
      .reverse()
      .map(
        (t) => `
        <tr>
          <td>${t.entry_date}</td>
          <td>${t.exit_date}</td>
          <td class="num">${fmtNum(t.shares)}</td>
          <td class="num">${fmtNum(t.entry_price)}</td>
          <td class="num">${fmtNum(t.exit_price)}</td>
          <td class="num ${clsSign(t.pnl)}">${t.pnl >= 0 ? "+" : ""}${fmtNum(t.pnl)} (${fmtPct(t.pnl_pct)})</td>
        </tr>`
      )
      .join("");
  }

  $("game-logs-list").innerHTML = g.logs
    .map((msg) => `<div class="log-item"><span>${msg}</span></div>`)
    .join("");
}

async function startGame() {
  stopGameAuto();
  try {
    const g = await api("/api/game/start", {
      method: "POST",
      body: JSON.stringify({
        symbol: $("game-symbol").value,
        initial_cash: parseFloat($("game-cash").value),
        play_bars: parseInt($("game-bars").value, 10),
        source: "auto",
      }),
    });
    renderGame(g);
    showToast(`Bắt đầu ván chơi thử ${g.symbol}! Chúc bạn giao dịch kỷ luật.`);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function stepGame(days = 1) {
  if (!gameState || gameState.finished) return;
  try {
    const g = await api("/api/game/step", {
      method: "POST",
      body: JSON.stringify({ game_id: gameState.game_id, days, game_token: gameState.game_token }),
    });
    renderGame(g);
  } catch (err) {
    stopGameAuto();
    showToast(err.message, true);
  }
}

async function tradeGame(side) {
  if (!gameState || gameState.finished) return;
  try {
    const g = await api("/api/game/trade", {
      method: "POST",
      body: JSON.stringify({
        game_id: gameState.game_id,
        side,
        alloc_pct: parseFloat($("game-alloc").value),
        game_token: gameState.game_token,
      }),
    });
    renderGame(g);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function finishGame() {
  if (!gameState || gameState.finished) return;
  stopGameAuto();
  try {
    const g = await api("/api/game/finish", {
      method: "POST",
      body: JSON.stringify({ game_id: gameState.game_id, game_token: gameState.game_token }),
    });
    renderGame(g);
  } catch (err) {
    showToast(err.message, true);
  }
}

function toggleGameAuto() {
  if (gameAutoTimer) {
    stopGameAuto();
  } else if (gameState && !gameState.finished) {
    $("btn-game-auto").textContent = "Tạm dừng";
    gameAutoTimer = setInterval(() => stepGame(1), 700);
  }
}

let cachedScores = [];

function renderScoreDetail(s) {
  if (!s) return;
  const b = s.breakdown;
  $("score-detail-title").textContent = `${s.symbol} · ${s.name} — ${s.total_score.toFixed(1)}/100 (${s.rating})`;
  $("score-detail-meta").textContent = `Vùng mua: ${s.entry_zone} đ · Hỗ trợ: ${fmtNum(b.technical.support)} · Kháng cự: ${fmtNum(b.technical.resistance)}`;
  $("score-detail-grid").innerHTML = `
    <div class="kpi" style="background:var(--bg-input);border:1px solid var(--border);border-radius:8px;padding:10px 12px">
      <span class="kpi-label">Kỹ thuật (${b.technical.score}/35)</span>
      <strong class="kpi-val" style="font-size:16px">${b.technical.trend}</strong>
      <span class="kpi-sub">RSI: ${b.technical.rsi14} · Vol x${b.technical.vol_ratio}</span>
    </div>
    <div class="kpi" style="background:var(--bg-input);border:1px solid var(--border);border-radius:8px;padding:10px 12px">
      <span class="kpi-label">Cơ bản (${b.fundamental.score}/35)</span>
      <strong class="kpi-val" style="font-size:16px">P/E ${b.fundamental.pe}</strong>
      <span class="kpi-sub">ROE ${b.fundamental.roe}% · EPS +${b.fundamental.eps_growth}%</span>
    </div>
    <div class="kpi" style="background:var(--bg-input);border:1px solid var(--border);border-radius:8px;padding:10px 12px">
      <span class="kpi-label">Thị trường (${b.market.score}/20)</span>
      <strong class="kpi-val" style="font-size:16px">${b.market.regime}</strong>
      <span class="kpi-sub">Độ rộng >EMA20: ${b.market.breadth_pct}%</span>
    </div>
    <div class="kpi" style="background:var(--bg-input);border:1px solid var(--border);border-radius:8px;padding:10px 12px">
      <span class="kpi-label">Rủi ro (${b.risk.score}/10)</span>
      <strong class="kpi-val" style="font-size:16px">ATR ${b.risk.atr_pct}%</strong>
      <span class="kpi-sub">GTGD TB: ${b.risk.avg_value_bn} tỷ/phiên</span>
    </div>
  `;
}

async function loadScores() {
  const btn = $("btn-refresh-scores");
  btn.disabled = true;
  btn.textContent = "Đang quét...";
  try {
    const res = await api("/api/scores");
    cachedScores = res.scores || [];
    const tbody = $("scores-tbody");
    tbody.innerHTML = cachedScores
      .map((s, idx) => {
        const tagCls = s.rating_level === "buy" ? "buy" : s.rating_level === "sell" ? "sell" : "lock";
        return `
        <tr data-score-idx="${idx}" style="cursor:pointer">
          <td>${idx + 1}</td>
          <td><strong>${s.symbol}</strong></td>
          <td>${s.exchange} · ${s.sector}</td>
          <td class="num">${fmtNum(s.price)}</td>
          <td class="num"><strong>${s.total_score.toFixed(1)}</strong></td>
          <td><span class="tag ${tagCls}">${s.rating}</span></td>
          <td class="num">${s.breakdown.technical.score}/35</td>
          <td class="num">${s.breakdown.fundamental.score}/35</td>
          <td class="num">${s.breakdown.market.score}/20</td>
          <td class="num">${s.breakdown.risk.score}/10</td>
          <td class="num neg">${fmtNum(s.stop_loss)}</td>
          <td class="num pos">${fmtNum(s.take_profit)}</td>
        </tr>`;
      })
      .join("");
    tbody.querySelectorAll("tr[data-score-idx]").forEach((tr) => {
      tr.addEventListener("click", () => renderScoreDetail(cachedScores[parseInt(tr.dataset.scoreIdx, 10)]));
    });
    if (cachedScores.length) renderScoreDetail(cachedScores[0]);
  } catch (err) {
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Quét toàn bộ mã";
  }
}

async function runValidation() {
  const btn = $("btn-run-validate");
  btn.disabled = true;
  btn.textContent = "Đang kiểm định...";
  try {
    const common = {
      symbol: $("val-symbol").value,
      strategy_id: $("val-strategy").value,
      num_bars: parseInt($("val-bars").value, 10),
      data_source: "auto",
      initial_capital: 100000000,
    };
    const [audit, wf] = await Promise.all([
      api("/api/audit", { method: "POST", body: JSON.stringify(common) }),
      api("/api/walk-forward", {
        method: "POST",
        body: JSON.stringify({ ...common, train_bars: 160, test_bars: 60, purge_days: 2 }),
      }),
    ]);

    // Render Lookahead Audit
    const tr = audit.truncation_test;
    const trBadge = $("audit-trunc-badge");
    trBadge.textContent = tr.passed ? `PASS (${tr.matched_trades} lệnh khớp)` : "FAIL";
    trBadge.className = `tag ${tr.passed ? "buy" : "sell"}`;
    $("audit-trunc-note").textContent = tr.note;

    $("audit-shift-tbody").innerHTML = audit.shift_test.rows
      .map(
        (r) => `
        <tr>
          <td><strong>${r.label}</strong></td>
          <td class="num ${clsSign(r.total_return_pct)}">${fmtPct(r.total_return_pct)}</td>
          <td class="num">${r.sharpe_ratio.toFixed(2)}</td>
          <td class="num">${r.profit_factor.toFixed(2)}</td>
          <td class="num">${r.win_rate_pct.toFixed(1)}%</td>
          <td class="num neg">${r.max_drawdown_pct.toFixed(2)}%</td>
          <td class="num">${r.total_trades}</td>
        </tr>`
      )
      .join("");
    $("audit-shift-note").textContent = `${audit.shift_test.note} (Chênh lệch Same vs Next: ${audit.shift_test.same_vs_next_gap_pct.toFixed(2)}%)`;

    // Render Walk-Forward Validation
    const sm = wf.summary;
    const vb = $("wf-verdict-badge");
    vb.textContent = sm.verdict;
    vb.className = `tag ${sm.verdict_level === "pass" ? "buy" : sm.verdict_level === "fail" ? "sell" : "lock"}`;
    $("wf-is-ret").textContent = fmtPct(sm.avg_is_return_pct);
    $("wf-is-ret").className = `kpi-val ${clsSign(sm.avg_is_return_pct)}`;
    $("wf-oos-ret").textContent = fmtPct(sm.avg_oos_return_pct);
    $("wf-oos-ret").className = `kpi-val ${clsSign(sm.avg_oos_return_pct)}`;
    $("wf-wfe").textContent = sm.wfe_ratio.toFixed(2);
    $("wf-sharpe-ratio").textContent = sm.oos_is_sharpe_ratio.toFixed(2);
    $("wf-verdict-note").textContent = sm.verdict_note;

    $("wf-folds-tbody").innerHTML = wf.folds
      .map((f) => {
        const pStr = Object.entries(f.best_params)
          .map(([k, v]) => `${k.replace("_period", "")}=${v}`)
          .join(", ");
        return `
        <tr>
          <td>#${f.fold}</td>
          <td>${f.train_range}</td>
          <td>${f.test_range}</td>
          <td><code>${pStr}</code></td>
          <td class="num ${clsSign(f.is_return_pct)}">${fmtPct(f.is_return_pct)}</td>
          <td class="num ${clsSign(f.oos_return_pct)}">${fmtPct(f.oos_return_pct)}</td>
          <td class="num">${f.is_sharpe.toFixed(2)}</td>
          <td class="num">${f.oos_sharpe.toFixed(2)}</td>
          <td class="num">${f.oos_trades}</td>
        </tr>`;
      })
      .join("");
  } catch (err) {
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Chạy Kiểm định Lookahead & Walk-Forward";
  }
}

async function init() {
  bindTabs();
  bindChartHover();

  try {
    const [symRes, stratRes] = await Promise.all([api("/api/symbols"), api("/api/strategies")]);
    state.symbols = symRes.symbols;
    state.strategies = stratRes.strategies;
    populateSelects();
  } catch (err) {
    showToast("Không thể kết nối API backend: " + err.message, true);
    return;
  }

  $("bt-strategy").addEventListener("change", renderStrategyParams);
  $("bt-sizing").addEventListener("change", () => {
    const showRisk = $("bt-sizing").value !== "fixed_pct";
    $("bt-risk-wrap").classList.toggle("hidden", !showRisk);
  });
  $("btn-run-backtest").addEventListener("click", runBacktest);
  $("btn-run-compare").addEventListener("click", runCompare);
  $("btn-run-validate").addEventListener("click", runValidation);
  $("btn-refresh-scores").addEventListener("click", loadScores);
  $("btn-game-start").addEventListener("click", startGame);
  $("btn-game-buy").addEventListener("click", () => tradeGame("BUY"));
  $("btn-game-sell").addEventListener("click", () => tradeGame("SELL"));
  $("btn-game-next1").addEventListener("click", () => stepGame(1));
  $("btn-game-next5").addEventListener("click", () => stepGame(5));
  $("btn-game-auto").addEventListener("click", toggleGameAuto);
  $("btn-game-finish").addEventListener("click", finishGame);

  document.addEventListener("keydown", (e) => {
    const activeGame = $("panel-game").classList.contains("active");
    if (!activeGame || !gameState || gameState.finished) return;
    if (e.code === "Space" && e.target.tagName !== "INPUT" && e.target.tagName !== "SELECT") {
      e.preventDefault();
      stepGame(1);
    }
  });

  $("btn-risk-save").addEventListener("click", async () => {
    try {
      const st = await api("/api/bot/risk", {
        method: "POST",
        body: JSON.stringify({
          max_drawdown_limit_pct: parseFloat($("risk-dd").value) / 100.0,
          max_single_alloc_pct: parseFloat($("risk-single").value) / 100.0,
          min_cash_reserve_pct: parseFloat($("risk-cash").value) / 100.0,
        }),
      });
      renderBotState(st);
      showToast("Đã cập nhật giới hạn quản trị rủi ro.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-cb-reset").addEventListener("click", async () => {
    try {
      const st = await api("/api/bot/reset-breaker", { method: "POST" });
      renderBotState(st);
      showToast("Đã gỡ ngắt mạch Circuit Breaker.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-bot-save").addEventListener("click", async () => {
    try {
      const st = await api("/api/bot/config", {
        method: "POST",
        body: JSON.stringify({
          symbol: $("bot-symbol").value,
          strategy_id: $("bot-strategy").value,
          params: {},
          allocation_pct: parseFloat($("bot-alloc").value) / 100.0,
          stop_loss_pct: parseFloat($("bot-sl").value) / 100.0,
          take_profit_pct: parseFloat($("bot-tp").value) / 100.0,
        }),
      });
      renderBotState(st);
      showToast("Đã lưu cấu hình bot tự động.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-bot-toggle").addEventListener("click", async () => {
    const turnOn = $("btn-bot-toggle").textContent.includes("Bật");
    try {
      const st = await api(`/api/bot/toggle?running=${turnOn}`, { method: "POST" });
      renderBotState(st);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-bot-step").addEventListener("click", async () => {
    try {
      const st = await api("/api/bot/step", { method: "POST" });
      renderBotState(st);
      showToast(st.last_scan ? st.last_scan.detail : "Đã quét phiên mới.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-bot-reset").addEventListener("click", async () => {
    try {
      const st = await api("/api/bot/reset", {
        method: "POST",
        body: JSON.stringify({ initial_cash: 200000000 }),
      });
      renderBotState(st);
      showToast("Đã reset tài khoản Paper Trading về 200 triệu VND.");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  const submitManualOrder = async (side) => {
    try {
      const res = await api("/api/bot/order", {
        method: "POST",
        body: JSON.stringify({
          symbol: $("ord-symbol").value,
          side,
          shares: parseInt($("ord-shares").value, 10),
          reason: "Lệnh thủ công từ giao diện",
        }),
      });
      renderBotState(res.state);
      showToast(`Đã khớp ${side === "BUY" ? "MUA" : "BÁN"} ${fmtNum(res.order.shares)} ${res.order.symbol}`);
    } catch (err) {
      showToast(err.message, true);
    }
  };
  $("btn-ord-buy").addEventListener("click", () => submitManualOrder("BUY"));
  $("btn-ord-sell").addEventListener("click", () => submitManualOrder("SELL"));

  window.addEventListener("resize", () => {
    clearTimeout(init._rz);
    init._rz = setTimeout(drawAllCharts, 80);
  });

  await Promise.all([runBacktest(), loadBotState()]);
}

document.addEventListener("DOMContentLoaded", init);
