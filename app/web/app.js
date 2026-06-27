/* CS Trade - concise trading desk frontend */

const STATE = {
  catalog: [],
  quotes: [],
  series: [],
  slots: [],
  summary: null,
  apiHealth: null,
  modelReport: null,
  marketHealth: null,
  smokeResult: null,
  recommendations: null,
  lastSearchItems: [],
  lastSearchLiveUsed: false,
  priceCache: new Map(),
  pendingPriceRequests: new Map(),
};

const VIEW = {
  evaluate: ["合成评估", "搜索饰品、加入材料槽，使用 T+7 模型计算期望与风险。"],
  report: ["模型报告", "训练样本、回测指标、特征重要性与策略图表。"],
};

const RARITY_CN = {
  consumer: "消费级",
  industrial: "工业级",
  mil_spec: "军规级",
  restricted: "受限",
  classified: "保密",
  covert: "隐秘",
  extraordinary: "非凡",
};

const WEAR_CN = {
  "Factory New": "崭新出厂",
  "Minimal Wear": "略有磨损",
  "Field-Tested": "久经沙场",
  "Well-Worn": "破损不堪",
  "Battle-Scarred": "战痕累累",
};

const WEARS = [
  { key: "Factory New", cn: "崭新出厂", lo: 0, hi: 0.07 },
  { key: "Minimal Wear", cn: "略有磨损", lo: 0.07, hi: 0.15 },
  { key: "Field-Tested", cn: "久经沙场", lo: 0.15, hi: 0.38 },
  { key: "Well-Worn", cn: "破损不堪", lo: 0.38, hi: 0.45 },
  { key: "Battle-Scarred", cn: "战痕累累", lo: 0.45, hi: 1 },
];

const RARITY_ORDER = ["consumer", "industrial", "mil_spec", "restricted", "classified", "covert"];

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));
let searchTimer = null;
let searchSeq = 0;
let searchAbort = null;
let slotSeq = 0;
let composingSearch = false;

document.addEventListener("DOMContentLoaded", async () => {
  wireNavigation();
  wireCoreRibbon();
  wireSearch();
  wireSlots();
  wireRefresh();
  wireSmokeTest();
  wireOpportunityScanner();
  updateHeader("evaluate");
  await loadAll();
  renderSlots();
  animateIn(".panel, .metric-card", 32);
});

function wireNavigation() {
  $$(".nav-tab").forEach((button) => {
    button.addEventListener("click", () => {
      const view = button.dataset.view;
      $$(".nav-tab").forEach((item) => item.classList.remove("active"));
      $$(".view").forEach((item) => item.classList.remove("active"));
      button.classList.add("active");
      $(`#view-${view}`).classList.add("active");
      updateHeader(view);
      if (view === "report") {
        loadModelReport();
      }
      animateIn(`#view-${view} .panel, #view-${view} .metric-card`, 28);
    });
  });
}

function wireCoreRibbon() {
  $$(".core-card").forEach((button) => {
    button.addEventListener("click", () => {
      const target = document.getElementById(button.dataset.focusPanel || "");
      if (!target) return;
      target.scrollIntoView({ behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches ? "auto" : "smooth", block: "start" });
      target.classList.remove("panel-pulse");
      window.requestAnimationFrame(() => target.classList.add("panel-pulse"));
      setTimeout(() => target.classList.remove("panel-pulse"), 920);
    });
  });
}

function updateHeader(view) {
  $("#viewTitle").textContent = VIEW[view][0];
  $("#viewSubtitle").textContent = VIEW[view][1];
}

function wireRefresh() {
  $("#refreshBtn").addEventListener("click", async () => {
    await loadAll();
    renderSlots();
    showToast("已刷新");
  });
}

function wireSmokeTest() {
  const button = $("#smokeTestBtn");
  if (!button) return;
  button.addEventListener("click", runFlowSmokeTest);
}

function wireOpportunityScanner() {
  const button = $("#scanRecipesBtn");
  const container = $("#recommendationResults");
  if (button) button.addEventListener("click", runOpportunityScan);
  if (container) {
    container.addEventListener("click", (event) => {
      const button = event.target.closest("[data-load-reco]");
      if (!button) return;
      loadRecommendationRecipe(Number(button.dataset.loadReco));
    });
  }
}

async function runFlowSmokeTest() {
  const button = $("#smokeTestBtn");
  const panel = $("#flowSmokePanel");
  button.disabled = true;
  button.textContent = "自检中...";
  if (panel) {
    panel.innerHTML = '<div class="flow-smoke-card loading">正在运行材料搜索、实时询价与合成评估链路...</div>';
  }
  try {
    const data = await api("/api/live/smoke-test?max_cases=2&max_outputs=3", { method: "POST" });
    STATE.smokeResult = data;
    renderSmokeResult(data);
    showToast(data.ok ? "流程自检完成" : "流程自检未通过");
  } catch (error) {
    if (panel) {
      panel.innerHTML = `<div class="flow-smoke-card error">流程自检失败：${esc(error.message)}</div>`;
    }
    showToast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "流程自检";
  }
}

function renderSmokeResult(data) {
  const panel = $("#flowSmokePanel");
  if (!panel) return;
  const cases = data.cases || [];
  panel.innerHTML = `<div class="flow-smoke-card">
    <div class="flow-smoke-head">
      <strong>流程自检</strong>
      <span class="${data.ok ? "ok" : "bad"}">${data.ok ? "通过" : "未通过"}</span>
    </div>
    <div class="flow-smoke-grid">
      ${cases.map((item) => `
        <div class="flow-smoke-case ${item.ok ? "ok" : "bad"}">
          <div class="flow-smoke-title">${esc(item.name || item.case_id)}</div>
          <div class="muted">${esc(item.material || item.error || "-")}</div>
          ${item.ok ? `
            <div class="flow-smoke-metrics">
              <span>材料价 ¥${money(item.material_price)} · ${esc(platformLabel(item.material_platform))}</span>
              <span>产物 ${item.output_count || 0} 种，已取价 ${item.fetched_output_quotes || 0}</span>
              <span>T+7 ROI ${pct(item.t7_roi)}</span>
            </div>
          ` : `<div class="flow-smoke-metrics"><span>${esc(item.error || "未知错误")}</span></div>`}
        </div>
      `).join("")}
    </div>
  </div>`;
}

async function runOpportunityScan() {
  const button = $("#scanRecipesBtn");
  const node = $("#recommendationResults");
  if (!button || !node) return;
  button.disabled = true;
  button.textContent = "扫描中...";
  node.innerHTML = '<div class="scan-empty">正在拉取当前市场价并计算候选组合...</div>';
  try {
    const data = await api("/api/live/opportunities", {
      method: "POST",
      body: JSON.stringify({
        budget: numberInput("#scanBudget", 2000),
        target_rarity: $("#scanTargetRarity").value,
        platform: "best",
        risk_level: $("#riskSelect").value,
        wear: $("#scanWear").value,
        stattrak: $("#scanType").value === "stattrak",
        cost_buffer_pct: numberInput("#scanCostBuffer", 3) / 100,
        min_roi: numberInput("#scanMinRoi", 0) / 100,
        max_loss_probability: 0.85,
        min_liquidity: numberInput("#scanMinLiquidity", 0),
        limit: 4,
        candidate_limit: 16,
      }),
    });
    STATE.recommendations = data.items || [];
    renderOpportunityResults(data);
    showToast(`扫描完成：${data.count || 0} 个候选`);
  } catch (error) {
    node.innerHTML = `<div class="scan-empty bad">扫描失败：${esc(error.message)}</div>`;
    showToast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "扫描机会";
  }
}

function renderOpportunityResults(data) {
  const node = $("#recommendationResults");
  if (!node) return;
  const items = data.items || [];
  if (!items.length) {
    node.innerHTML = `<div class="scan-empty">暂未发现满足条件的正期望候选。已扫描 ${data.scanned_candidates || 0} 个材料，可以放宽 ROI、提高预算或降低流动性要求。</div>`;
    return;
  }
  node.innerHTML = `<div class="scan-summary">已扫描 ${Number(data.scanned_candidates || 0).toLocaleString("zh-CN")} 个候选，返回 ${items.length} 个机会。</div>` + items.map((item, index) => {
    const scan = item.scan || {};
    const plain = item.plain_summary || {};
    const success = plain.predicted_success_rate ?? item.trading_metrics?.profit_probability;
    const quoted = Number(scan.quoted_outputs || 0);
    const outputCount = Number(scan.output_count || 0);
    const topOutcomes = (item.outcomes || [])
      .slice()
      .sort((a, b) => Number(b.probability || 0) - Number(a.probability || 0))
      .slice(0, 3);
    return `<div class="reco-card">
      <div class="reco-top">
        <div>
          <div class="reco-title">${esc(scan.material_market_hash_name || item.recipe_id)}</div>
          <div class="reco-meta">${esc(scan.collection || "")} · ${scan.contract_size || 10} 件 · ${scan.stattrak ? "暗金 StatTrak" : "普通/纪念品"} · ${esc(WEAR_CN[scan.wear] || scan.wear || "")} · ${esc(platformLabel(scan.material_platform))}</div>
        </div>
        <button class="primary-button btn-sm" data-load-reco="${index}">套用</button>
      </div>
      <div class="reco-metrics">
        <span class="${item.t7_roi >= 0 ? "good" : "bad"}">ROI ${pct(item.t7_roi)}</span>
        <span class="${item.t7_profit >= 0 ? "good" : "bad"}">预计损益 ¥${money(item.t7_profit)}</span>
        <span class="${success >= 0.55 ? "good" : success >= 0.35 ? "warn" : "bad"}">预测成功率 ${pct(success)}</span>
        <span class="${plain.loss_probability <= 0.35 ? "good" : plain.loss_probability <= 0.65 ? "warn" : "bad"}">亏损概率 ${pct(plain.loss_probability)}</span>
        <span>报价覆盖 ${quoted}/${outputCount}</span>
        <span>材料价 ¥${money(scan.material_price)} → 成本价 ¥${money(scan.buffered_material_price)}</span>
      </div>
      <div class="reco-outcomes">
        ${topOutcomes.map((outcome) => `<div>
          <strong>${esc(outcome.localized_name || outcome.market_hash_name)}</strong>
          <span>${pct(outcome.probability)} · ${esc(WEAR_CN[outcome.wear] || outcome.wear || "")} · P50 ¥${money(outcome.t7_prediction?.p50)}</span>
        </div>`).join("")}
      </div>
    </div>`;
  }).join("");
  animateIn("#recommendationResults .reco-card", 22);
}

function loadRecommendationRecipe(index) {
  const item = STATE.recommendations?.[index];
  if (!item?.materials?.length) return;
  const first = item.materials[0];
  const skin = STATE.catalog.find((candidate) => candidate.id === first.skin_id);
  if (!skin) {
    showToast("本地目录中未找到推荐材料");
    return;
  }
  const max = item.scan?.contract_size || item.materials.length || 10;
  $("#contractSelect").value = String(max);
  STATE.slots = [];
  for (const material of item.materials.slice(0, max)) {
    const wearKey = material.wear || item.scan?.wear || "Factory New";
    const marketHash = marketHashForSkin(skin, wearKey, Boolean(material.stattrak));
    const slot = createSlot({
      skin,
      wearKey,
      floatValue: material.float_value,
      stattrak: Boolean(material.stattrak),
      marketHash,
    });
    slot.price = Number(material.buy_price || item.scan?.buffered_material_price || 0);
    slot.liquidity = Number(material.liquidity || item.scan?.material_liquidity || 0);
    slot.loadingPrice = false;
    slot.priceSource = "scan_opportunity";
    slot.pricePlatform = item.scan?.material_platform || material.platform || "best";
    slot.priceReturnedName = item.scan?.material_market_hash_name || marketHash;
    STATE.priceCache.set(marketHash, {
      quote: {
        sell_price: slot.price,
        sell_num: slot.liquidity,
        buy_num: 0,
        turnover_7d: 0,
        platform: slot.pricePlatform,
        market_hash_name: slot.priceReturnedName,
        source: "scan_opportunity",
      },
      source: "scan_opportunity",
    });
    STATE.slots.push(slot);
  }
  syncSearchFiltersToConstraint();
  renderSlots();
  renderCurrentSearchResults();
  renderEvaluation(item, $("#evalResult"));
  $("#evalEmpty").style.display = "none";
  showToast("已套用推荐组合");
}

async function loadAll() {
  const online = await refreshHealth();
  if (!online) {
    renderSlots();
    return;
  }
  await Promise.allSettled([loadCatalog(), loadStorageSummary(), loadMarketHealth()]);
  await Promise.allSettled([loadSeries(), loadModelReport()]);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const text = await response.text();
  const data = text ? JSON.parse(text) : {};
  if (!response.ok) {
    throw new Error(data.detail || response.statusText);
  }
  return data;
}

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function money(value) {
  if (value === undefined || value === null || Number.isNaN(Number(value))) return "-";
  return Number(value).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function pct(value) {
  if (value === undefined || value === null || Number.isNaN(Number(value))) return "-";
  return `${(Number(value) * 100).toFixed(2)}%`;
}

function num(value, digits = 2) {
  if (value === undefined || value === null || Number.isNaN(Number(value))) return "-";
  return Number(value).toFixed(digits);
}

function numberInput(selector, fallback = 0) {
  const value = Number($(selector).value);
  return Number.isFinite(value) ? value : fallback;
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  setTimeout(() => toast.classList.remove("show"), 3000);
}

function animateIn(selector, stagger = 24) {
  if (!document.body.animate || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) return;
  $$(selector).slice(0, 24).forEach((node, index) => {
    node.animate(
      [
        { opacity: 0, transform: "translateY(10px)" },
        { opacity: 1, transform: "translateY(0)" },
      ],
      {
        delay: index * stagger,
        duration: 260,
        easing: "cubic-bezier(.2,.8,.2,1)",
        fill: "both",
      },
    );
  });
}

async function refreshHealth() {
  const dot = $("#apiStatusDot");
  const text = $("#apiStatusText");
  try {
    const health = await api("/health");
    STATE.apiHealth = health;
    dot.classList.remove("bad", "warn");
    dot.classList.add("ok");
    text.textContent = "后端在线";
    return true;
  } catch (error) {
    STATE.apiHealth = { error: error.message };
    dot.classList.remove("ok", "warn");
    dot.classList.add("bad");
    text.textContent = "后端未连接";
    renderMarketHealth();
    return false;
  }
}

async function loadCatalog() {
  const data = await api("/api/catalog");
  STATE.catalog = data.skins || [];
  STATE.quotes = data.quotes || [];
}

async function loadStorageSummary() {
  STATE.summary = await api("/api/storage/summary");
}

async function loadMarketHealth() {
  try {
    const [csqaq, metrics] = await Promise.all([
      api("/api/csqaq/status"),
      api("/api/algorithm/metrics"),
    ]);
    STATE.marketHealth = { csqaq, metrics };
  } catch (error) {
    STATE.marketHealth = { error: error.message };
  }
  renderMarketHealth();
}

async function loadSeries() {
  try {
    const data = await api("/api/market/series");
    STATE.series = data.items || [];
  } catch {
    STATE.series = [];
  }
  populateSearchFilters();
}

async function loadModelReport() {
  try {
    STATE.modelReport = await api("/api/model/report");
    renderModelReport();
  } catch (error) {
    console.error(error);
  }
}

function populateSearchFilters() {
  $("#searchRarity").innerHTML =
    '<option value="">全部稀有度</option>' +
    Object.entries(RARITY_CN).map(([key, label]) => `<option value="${key}">${label}</option>`).join("");

  const counts = new Map();
  for (const skin of STATE.catalog) {
    if (!skin.collection) continue;
    counts.set(skin.collection, (counts.get(skin.collection) || 0) + 1);
  }
  const options = [...counts.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 220)
    .map(([name, count]) => `<option value="${esc(name)}">${esc(name)} (${count})</option>`)
    .join("");
  $("#searchCollection").innerHTML = `<option value="">全部收藏品</option>${options}`;
  syncSearchFiltersToConstraint();
  renderConstraintBar();
}

function renderMarketHealth() {
  const node = $("#marketHealth");
  if (!node) return;
  const health = STATE.marketHealth || {};
  const csqaq = health.csqaq || {};
  const metrics = health.metrics?.system_status || {};
  const tokenOk = Boolean(csqaq.token_configured);
  const marketOk = tokenOk && !csqaq.last_bind_error;
  const backendOnline = !STATE.apiHealth?.error;
  const statusParts = [
    `<span class="${backendOnline ? "ok" : "bad"}">后端 ${backendOnline ? "在线" : "未连接"}</span>`,
    `<span class="${marketOk ? "ok" : tokenOk ? "warn" : "bad"}">行情端口 ${marketOk ? "可用" : tokenOk ? "需检查绑定" : "未配置 token"}</span>`,
    `<span>默认询价：多平台最优价</span>`,
    `<span>目录 ${Number(metrics.catalog_skins || STATE.catalog.length || 0).toLocaleString("zh-CN")} 件</span>`,
    `<span>缓存报价 ${Number(metrics.quotes_count || STATE.quotes.length || 0).toLocaleString("zh-CN")} 条</span>`,
  ];
  if (csqaq.last_bind_error) {
    statusParts.push(`<span class="warn" title="${esc(csqaq.last_bind_error)}">绑定异常</span>`);
  }
  if (health.error) {
    statusParts.push(`<span class="bad">状态读取失败：${esc(health.error)}</span>`);
  }
  if (STATE.apiHealth?.error) {
    statusParts.push(`<span class="bad">连接失败：${esc(STATE.apiHealth.error)}</span>`);
  }
  node.innerHTML = statusParts.join("");
}

function wireSlots() {
  $("#contractSelect").addEventListener("change", () => {
    const invalid = STATE.slots.find((slot) => !canUseSkinForSlot(slot.skin, slot.stattrak).ok);
    if (invalid) {
      STATE.slots = [];
      $("#evalResult").innerHTML = "";
      $("#evalEmpty").style.display = "";
      showToast("合同类型已变更，已清空不兼容材料");
    }
    syncSearchFiltersToConstraint();
    renderSlots();
    refreshSearchIfActive();
  });
  $("#clearSlotsBtn").addEventListener("click", () => {
    STATE.slots = [];
    renderSlots();
    $("#evalResult").innerHTML = "";
    $("#evalEmpty").style.display = "";
  });
  $("#evaluateBtn").addEventListener("click", evaluateCurrentRecipe);
  $("#slotArea").addEventListener("input", handleSlotInput);
  $("#slotArea").addEventListener("click", handleSlotClick);
}

function currentRecipeConstraint() {
  const max = Number($("#contractSelect").value) || 10;
  const first = STATE.slots[0];
  if (first) {
    return {
      max,
      locked: true,
      rarity: first.skin.rarity,
      stattrak: Boolean(first.stattrak),
      label: `${RARITY_CN[first.skin.rarity] || first.skin.rarity} · ${first.stattrak ? "暗金 StatTrak" : "普通/纪念品"}`,
    };
  }
  return {
    max,
    locked: false,
    rarity: max === 5 ? "covert" : "",
    stattrak: null,
    label: max === 5 ? "仅隐秘级，5 件合成刀/手套" : "同稀有度 10 件，暗金 StatTrak 与普通不可混用",
  };
}

function canUseSkinForSlot(skin, stattrak = false) {
  const constraint = currentRecipeConstraint();
  if (!skin) return { ok: false, reason: "饰品目录未加载" };
  if (!RARITY_ORDER.includes(skin.rarity)) return { ok: false, reason: "该资产不能参与合成" };
  if (constraint.max === 5 && skin.rarity !== "covert") {
    return { ok: false, reason: "5 件合同只能加入隐秘级材料" };
  }
  if (constraint.max === 10 && skin.rarity === "covert") {
    return { ok: false, reason: "隐秘级材料请切换到 5 件合同" };
  }
  if (constraint.locked && skin.rarity !== constraint.rarity) {
    return { ok: false, reason: `当前组合已锁定为 ${RARITY_CN[constraint.rarity] || constraint.rarity}` };
  }
  if (stattrak && (skin.is_souvenir || !skin.stattrak_eligible)) {
    return { ok: false, reason: "该材料没有 StatTrak 版本" };
  }
  if (constraint.locked && Boolean(stattrak) !== constraint.stattrak) {
    return { ok: false, reason: constraint.stattrak ? "当前组合只能继续加入暗金 StatTrak 材料" : "当前组合不能混入暗金 StatTrak 材料" };
  }
  return { ok: true, reason: "" };
}

function syncSearchFiltersToConstraint() {
  const constraint = currentRecipeConstraint();
  if (constraint.rarity) {
    $("#searchRarity").value = constraint.rarity;
  } else if ($("#contractSelect").value === "10" && $("#searchRarity").value === "covert") {
    $("#searchRarity").value = "";
  }
}

function renderConstraintBar() {
  const bar = $("#constraintBar");
  if (!bar) return;
  const constraint = currentRecipeConstraint();
  const remaining = Math.max(0, constraint.max - STATE.slots.length);
  const lockedText = constraint.locked ? `已锁定 ${constraint.label}` : constraint.label;
  bar.innerHTML = `
    <span>${esc(lockedText)}</span>
    <span>还需 ${remaining} 件</span>
    <span>${constraint.max === 5 ? "特殊合同" : "标准合同"}</span>
  `;
}

function refreshSearchIfActive() {
  const query = $("#skinSearch").value.trim();
  if (query || $("#searchRarity").value || $("#searchCollection").value) {
    doSearch();
  }
}

function renderSlots() {
  const max = Number($("#contractSelect").value) || 10;
  if (STATE.slots.length > max) {
    STATE.slots = STATE.slots.slice(0, max);
    showToast(`已限制为 ${max} 件材料`);
  }
  const area = $("#slotArea");
  if (!STATE.slots.length) {
    area.innerHTML = '<div class="empty-state">搜索饰品后点击“加入材料”。没有实时价时可手动填买入价。</div>';
  } else {
    area.innerHTML = STATE.slots.map((slot, index) => slotCard(slot, index)).join("");
  }
  animateIn("#slotArea .slot-card", 18);
  renderConstraintBar();

  const total = STATE.slots.reduce((sum, slot) => sum + Number(slot.price || 0), 0);
  $("#totalCostDisplay").textContent = `¥${money(total)}`;
  $("#slotCountDisplay").textContent = `${STATE.slots.length}/${max}`;
  const button = $("#evaluateBtn");
  if (STATE.slots.length < max) {
    button.disabled = true;
    button.textContent = `还需${max - STATE.slots.length}件`;
  } else {
    button.disabled = false;
    button.textContent = "开始评估";
  }
}

function slotCard(slot, index) {
  const priceStatus = slot.loadingPrice
    ? '<div class="slot-status muted">正在拉取现价...</div>'
    : slot.priceSource
      ? `<div class="slot-status muted" title="${esc(slot.priceError || slot.priceReturnedName || slot.priceObservedAt || "")}">${esc(priceSourceLabel(slot.priceSource, slot.pricePlatform))}</div>`
      : "";
  return `<div class="slot-card">
    <div class="slot-left">
      ${slot.skin.image_url ? `<img src="${esc(slot.skin.image_url)}" class="slot-thumb" />` : '<div class="asset-thumb empty"></div>'}
      <div>
        <div class="slot-name">${esc(slot.skin.localized_name || slot.skin.market_hash_base)}</div>
        <div class="slot-meta">${esc(slot.skin.collection)} · ${RARITY_CN[slot.skin.rarity] || slot.skin.rarity} · ${slot.stattrak ? "暗金 StatTrak" : slot.skin.is_souvenir ? "纪念品" : "普通"} · ${WEAR_CN[slot.wearKey] || slot.wearKey}</div>
        <div class="slot-code" title="${esc(slot.priceError || slot.priceReturnedName || slot.marketHash)}">${esc(slot.priceReturnedName || slot.marketHash)}</div>
        <div class="slot-float-row">
          <label>浮点 <input type="number" class="slot-float-input" data-idx="${index}" value="${Number(slot.float || 0).toFixed(4)}" step="0.0001" min="${slot.skin.min_float || 0}" max="${slot.skin.max_float || 1}" /></label>
          <label>买入价 <input type="number" class="slot-price-input" data-idx="${index}" value="${Number(slot.price || 0).toFixed(2)}" step="0.01" min="0" /></label>
        </div>
      </div>
    </div>
    <div class="slot-right">
      <div class="slot-price">¥${money(slot.price)}</div>
      ${priceStatus}
      <div class="slot-actions">
        <button class="btn-sm" data-copy="${index}" title="复制 1 件，不重新拉价">复制</button>
        <button class="btn-sm" data-fill-slot="${index}" title="补满剩余材料，不重新拉价">补满</button>
        <button class="btn-sm" data-refresh-price="${index}" title="重新拉取该磨损市场价">刷新价</button>
        <button class="btn-danger btn-sm" data-del="${index}">×</button>
      </div>
    </div>
  </div>`;
}

function handleSlotInput(event) {
  const target = event.target;
  if (target.classList.contains("slot-float-input")) {
    const index = Number(target.dataset.idx);
    if (STATE.slots[index]) STATE.slots[index].float = Number(target.value) || 0;
    return;
  }
  if (target.classList.contains("slot-price-input")) {
    const index = Number(target.dataset.idx);
    if (!STATE.slots[index]) return;
    STATE.slots[index].price = Number(target.value) || 0;
    STATE.slots[index].manualPrice = true;
    STATE.slots[index].loadingPrice = false;
    updateCostBar();
  }
}

function handleSlotClick(event) {
  const del = event.target.closest("[data-del]");
  const copy = event.target.closest("[data-copy]");
  const fill = event.target.closest("[data-fill-slot]");
  const refresh = event.target.closest("[data-refresh-price]");
  if (del) {
    STATE.slots.splice(Number(del.dataset.del), 1);
    syncSearchFiltersToConstraint();
    renderSlots();
    renderCurrentSearchResults();
    return;
  }
  if (copy) {
    copySlot(Number(copy.dataset.copy), 1);
    return;
  }
  if (fill) {
    const max = Number($("#contractSelect").value) || 10;
    copySlot(Number(fill.dataset.fillSlot), Math.max(0, max - STATE.slots.length));
    return;
  }
  if (refresh) {
    refreshSlotPrice(Number(refresh.dataset.refreshPrice));
  }
}

function updateCostBar() {
  const max = Number($("#contractSelect").value) || 10;
  const total = STATE.slots.reduce((sum, slot) => sum + Number(slot.price || 0), 0);
  $("#totalCostDisplay").textContent = `¥${money(total)}`;
  $("#slotCountDisplay").textContent = `${STATE.slots.length}/${max}`;
}

function wireSearch() {
  $("#searchBtn").addEventListener("click", doSearch);
  $("#searchRarity").addEventListener("change", doSearch);
  $("#searchCollection").addEventListener("change", doSearch);
  $("#defaultTypeSelect").addEventListener("change", () => renderCurrentSearchResults());
  $("#searchResults").addEventListener("click", handleSearchResultClick);
  $("#searchResults").addEventListener("change", handleSearchResultChange);
  $("#skinSearch").addEventListener("compositionstart", () => {
    composingSearch = true;
  });
  $("#skinSearch").addEventListener("compositionend", () => {
    composingSearch = false;
    doSearch();
  });
  $("#skinSearch").addEventListener("input", () => {
    if (composingSearch) return;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      const query = $("#skinSearch").value.trim();
      if (query.length >= 1 || $("#searchRarity").value || $("#searchCollection").value) {
        doSearch();
      } else {
        $("#searchResults").innerHTML = "";
      }
    }, 180);
  });
  $("#skinSearch").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      doSearch();
    }
  });
}

async function doSearch() {
  const seq = ++searchSeq;
  const query = $("#skinSearch").value.trim();
  syncSearchFiltersToConstraint();
  const constraint = currentRecipeConstraint();
  const rarity = constraint.rarity || $("#searchRarity").value;
  const collection = $("#searchCollection").value;
  if (!query && !rarity && !collection) {
    showToast("请输入关键词或选择筛选条件");
    return;
  }
  if (searchAbort) {
    searchAbort.abort();
  }
  searchAbort = new AbortController();
  $("#searchResults").innerHTML = '<div class="empty-state">搜索中...</div>';
  try {
    const data = await api("/api/market/items/search", {
      method: "POST",
      signal: searchAbort.signal,
      body: JSON.stringify({ q: query || undefined, series: collection || undefined, rarity: rarity || undefined, limit: 60 }),
    });
    if (seq !== searchSeq) return;
    let items = data.items || [];
    if (!items.length) {
      items = localSearchItems(query, collection, rarity, 60);
    }
    if (!items.length) {
      $("#searchResults").innerHTML = '<div class="empty-state">未找到可用饰品。可以换关键词或降低筛选条件。</div>';
      return;
    }
    STATE.lastSearchItems = items;
    STATE.lastSearchLiveUsed = Boolean(data.live_used);
    renderCurrentSearchResults();
  } catch (error) {
    if (error.name === "AbortError" || seq !== searchSeq) return;
    const fallback = localSearchItems(query, collection, rarity, 60);
    if (fallback.length) {
      STATE.lastSearchItems = fallback;
      STATE.lastSearchLiveUsed = false;
      renderCurrentSearchResults("接口搜索失败，已使用本地目录兜底");
      return;
    }
    $("#searchResults").innerHTML = `<div class="empty-state">搜索失败：${esc(error.message)}</div>`;
  }
}

function renderCurrentSearchResults(note = "") {
  const items = STATE.lastSearchItems || [];
  const sourceNote = note
    ? `<div class="muted search-source-note">${esc(note)}</div>`
    : STATE.lastSearchLiveUsed
      ? '<div class="muted search-source-note">已使用 CSQAQ 实时模糊搜索补全结果</div>'
      : "";
  $("#searchResults").innerHTML = sourceNote + items.map(searchHit).join("");
  animateIn("#searchResults .search-hit", 8);
}

function preferredMaterialType(typeOptions) {
  const preferred = $("#defaultTypeSelect")?.value || "standard";
  return typeOptions.some((option) => option.value === preferred)
    ? preferred
    : (typeOptions[0]?.value || "standard");
}

function searchHit(item) {
  const skin = STATE.catalog.find((candidate) => candidate.id === item.id) || item;
  const options = wearOptionsForSkin(skin);
  const typeOptions = materialTypeOptions(skin);
  const selectedType = preferredMaterialType(typeOptions);
  const selectedStatTrak = selectedType === "stattrak";
  const compatibility = canUseSkinForSlot(skin, selectedStatTrak);
  const disabledAttr = compatibility.ok ? "" : " disabled";
  const titleAttr = compatibility.ok ? "" : ` title="${esc(compatibility.reason)}"`;
  return `<div class="search-hit">
    <div class="search-hit-main">
      ${skin.image_url ? `<img src="${esc(skin.image_url)}" class="search-hit-thumb" />` : '<div class="search-hit-thumb-empty">?</div>'}
      <div>
        <div class="search-hit-name">${esc(skin.localized_name || skin.market_hash_base || "未知饰品")}</div>
        <div class="search-hit-meta">${esc(skin.collection || "")} · ${RARITY_CN[skin.rarity] || skin.rarity} · ${num(skin.min_float, 3)}-${num(skin.max_float, 3)}</div>
      </div>
    </div>
    <div class="search-hit-actions">
      <select class="search-wear-select" data-skin-id="${esc(skin.id)}">
        ${options.map((option) => `<option value="${option.key}|${option.float.toFixed(5)}">${option.cn} f≈${option.float.toFixed(5)}</option>`).join("")}
      </select>
      <select class="search-type-select" data-skin-id="${esc(skin.id)}">
        ${typeOptions.map((option) => `<option value="${option.value}"${option.value === selectedType ? " selected" : ""}>${option.label}</option>`).join("")}
      </select>
      <button class="primary-button btn-sm add-to-slot-btn" data-action="add" data-skin-id="${esc(skin.id)}"${disabledAttr}${titleAttr}>加入</button>
      <button class="secondary-button btn-sm add-to-slot-btn" data-action="fill" data-skin-id="${esc(skin.id)}"${disabledAttr}${titleAttr}>补满</button>
      ${compatibility.ok ? "" : `<span class="compat-reason">${esc(compatibility.reason)}</span>`}
    </div>
  </div>`;
}

function handleSearchResultClick(event) {
  const button = event.target.closest(".add-to-slot-btn");
  if (!button) return;
  addSearchHitToSlot(button, button.dataset.action === "fill" ? "fill" : "single");
}

function handleSearchResultChange(event) {
  const target = event.target;
  if (!target.classList.contains("search-type-select")) return;
  const row = target.closest(".search-hit");
  const skin = STATE.catalog.find((candidate) => candidate.id === target.dataset.skinId);
  if (!row || !skin) return;
  const stattrak = target.value === "stattrak";
  const compatibility = canUseSkinForSlot(skin, stattrak);
  row.querySelectorAll(".add-to-slot-btn").forEach((button) => {
    button.disabled = !compatibility.ok;
    button.title = compatibility.ok ? "" : compatibility.reason;
  });
  const old = row.querySelector(".compat-reason");
  if (old) old.remove();
  if (!compatibility.ok) {
    const reason = document.createElement("span");
    reason.className = "compat-reason";
    reason.textContent = compatibility.reason;
    row.querySelector(".search-hit-actions").appendChild(reason);
  }
}

function localSearchItems(query, collection, rarity, limit = 60) {
  const q = normalizeText(query);
  const scored = [];
  for (const skin of STATE.catalog) {
    if (!canUseSkinForSlot(skin, false).ok && !canUseSkinForSlot(skin, true).ok) continue;
    if (collection && skin.collection !== collection) continue;
    if (rarity && skin.rarity !== rarity) continue;
    const haystack = normalizeText(`${skin.localized_name || ""}${skin.market_hash_base || ""}${skin.collection || ""}`);
    const exact = q && haystack.includes(q);
    if (q && !exact) continue;
    scored.push([exact ? 2 : 1, skin]);
  }
  return scored
    .sort((a, b) => b[0] - a[0] || String(a[1].collection).localeCompare(String(b[1].collection), "zh-CN"))
    .slice(0, limit)
    .map((row) => row[1]);
}

function normalizeText(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/\((factory new|minimal wear|field-tested|well-worn|battle-scarred)\)/g, "")
    .replace(/[™★|（）()[\]·\s_\\/\-:：]/g, "");
}

function materialTypeOptions(skin) {
  const constraint = currentRecipeConstraint();
  const standardLabel = skin.is_souvenir ? "纪念品" : "普通";
  if (constraint.locked && constraint.stattrak) {
    return skin.stattrak_eligible && !skin.is_souvenir
      ? [{ value: "stattrak", label: "暗金 StatTrak" }]
      : [{ value: "standard", label: "非暗金" }];
  }
  if (constraint.locked && !constraint.stattrak) {
    return [{ value: "standard", label: standardLabel }];
  }
  const options = [{ value: "standard", label: standardLabel }];
  if (skin.stattrak_eligible && !skin.is_souvenir) {
    options.push({ value: "stattrak", label: "暗金 StatTrak" });
  }
  return options;
}

function wearOptionsForSkin(skin) {
  const minFloat = Number(skin.min_float ?? 0);
  const maxFloat = Number(skin.max_float ?? 1);
  const options = [];
  for (const wear of WEARS) {
    const lo = Math.max(minFloat, wear.lo);
    const hi = Math.min(maxFloat, wear.hi);
    if (hi <= lo) continue;
    options.push({ ...wear, float: lo + (hi - lo) * 0.35 });
  }
  if (!options.length) {
    options.push({ key: "Field-Tested", cn: "久经沙场", float: Math.min(Math.max(minFloat, 0.15), maxFloat) });
  }
  return options;
}

async function addSearchHitToSlot(button, mode = "single") {
  const max = Number($("#contractSelect").value) || 10;
  if (STATE.slots.length >= max) {
    showToast(`材料已满 ${max} 件`);
    return;
  }
  const skin = STATE.catalog.find((candidate) => candidate.id === button.dataset.skinId);
  if (!skin) {
    showToast("饰品目录未加载");
    return;
  }
  const row = button.closest(".search-hit");
  const select = row.querySelector(".search-wear-select");
  const [wearKey, floatValue] = select.value.split("|");
  const typeSelect = row.querySelector(".search-type-select");
  const stattrak = typeSelect?.value === "stattrak";
  const compatibility = canUseSkinForSlot(skin, stattrak);
  if (!compatibility.ok) {
    showToast(compatibility.reason);
    return;
  }
  const marketHash = marketHashForSkin(skin, wearKey, stattrak);
  const addCount = mode === "fill" ? Math.max(1, max - STATE.slots.length) : 1;
  const newSlots = [];
  for (let i = 0; i < addCount && STATE.slots.length < max; i += 1) {
    const slot = createSlot({ skin, wearKey, floatValue: Number(floatValue), stattrak, marketHash });
    applyCachedPrice(slot);
    STATE.slots.push(slot);
    newSlots.push(slot);
  }
  renderSlots();
  showToast(addCount > 1 ? `已补入 ${newSlots.length} 件同款材料` : `已加入：${skin.localized_name || skin.market_hash_base}`);
  syncSearchFiltersToConstraint();
  button.disabled = true;
  renderCurrentSearchResults();
  const needFetch = newSlots.some((slot) => slot.loadingPrice);
  if (!needFetch) {
    button.disabled = false;
    return;
  }
  try {
    await hydrateSlotsPrice(marketHash, true);
  } catch (error) {
    STATE.slots
      .filter((slot) => slot.marketHash === marketHash && slot.loadingPrice)
      .forEach((slot) => markSlotPriceMissing(slot, error.message));
  } finally {
    button.disabled = false;
    renderSlots();
    renderCurrentSearchResults();
  }
}

function createSlot({ skin, wearKey, floatValue, stattrak, marketHash }) {
  return {
    uid: ++slotSeq,
    skin,
    wearKey,
    stattrak,
    float: Number(floatValue),
    price: 0,
    liquidity: 0,
    marketHash,
    loadingPrice: true,
    manualPrice: false,
    priceSource: null,
  };
}

function applyCachedPrice(slot) {
  const cached = STATE.priceCache.get(slot.marketHash);
  if (!cached) return false;
  applyPricePayload(slot, cached.quote, cached.diagnostic, cached.error, cached.source || "session_cache");
  slot.loadingPrice = false;
  return true;
}

async function fetchMarketPrice(marketHash, force = false) {
  if (!force && STATE.priceCache.has(marketHash)) {
    return STATE.priceCache.get(marketHash);
  }
  if (!force && STATE.pendingPriceRequests.has(marketHash)) {
    return STATE.pendingPriceRequests.get(marketHash);
  }
  const request = api("/api/live/prices", {
    method: "POST",
    body: JSON.stringify({
      market_hash_names: [marketHash],
      platform: "best",
      force_refresh: force,
      allow_fallback: true,
    }),
  }).then((data) => {
    const payload = {
      quote: (data.items || {})[marketHash],
      diagnostic: data.diagnostics?.items?.[marketHash],
      error: data.error || "",
      source: force ? "refreshed" : "live",
    };
    STATE.priceCache.set(marketHash, payload);
    return payload;
  }).finally(() => {
    STATE.pendingPriceRequests.delete(marketHash);
  });
  STATE.pendingPriceRequests.set(marketHash, request);
  return request;
}

async function hydrateSlotsPrice(marketHash, force = false) {
  const payload = await fetchMarketPrice(marketHash, force);
  STATE.slots
    .filter((slot) => slot.marketHash === marketHash)
    .forEach((slot) => {
      if (slot.manualPrice && !force) return;
      applyPricePayload(slot, payload.quote, payload.diagnostic, payload.error, force ? "refresh" : "session_cache");
      slot.loadingPrice = false;
    });
}

function applyPricePayload(slot, quote, diagnostic, error, source) {
  slot.priceDiagnostic = diagnostic || null;
  if (quote && diagnostic && diagnostic.exact_match === false && diagnostic.requested_wear) {
    markSlotPriceMissing(
      slot,
      `行情返回 ${diagnostic.returned_wear || "未知磨损"} / ${diagnostic.returned_variant || "未知类型"}，未匹配请求的 ${diagnostic.requested_wear} / ${diagnostic.requested_variant}。`,
    );
    return;
  }
  if (quote && !slot.manualPrice) {
    slot.price = Number(quote.sell_price || 0);
    slot.liquidity = Number(quote.sell_num || 0) + Number(quote.buy_num || 0) + Number(quote.turnover_7d || 0);
    slot.priceSource = source === "session_cache" ? "session_cache" : (quote.source || "quote");
    slot.pricePlatform = quote.platform || "market";
    slot.priceObservedAt = quote.observed_at || "";
    slot.priceReturnedName = quote.market_hash_name || slot.marketHash;
    slot.priceError = "";
    return;
  }
  markSlotPriceMissing(slot, error || (diagnostic?.missing ? "市场价端口未返回该磨损商品。" : ""));
}

function markSlotPriceMissing(slot, message = "") {
  if (!slot.manualPrice) {
    slot.priceSource = "missing_live_price";
    slot.priceReturnedName = slot.priceDiagnostic?.returned_market_hash_name || slot.marketHash;
    slot.priceError = message || "市场价端口未返回该磨损商品。";
  }
  slot.loadingPrice = false;
}

function copySlot(index, count = 1) {
  const source = STATE.slots[index];
  const max = Number($("#contractSelect").value) || 10;
  if (!source || count <= 0) return;
  const compatibility = canUseSkinForSlot(source.skin, source.stattrak);
  if (!compatibility.ok) {
    showToast(compatibility.reason);
    return;
  }
  let added = 0;
  for (let i = 0; i < count && STATE.slots.length < max; i += 1) {
    STATE.slots.push({
      ...source,
      uid: ++slotSeq,
      manualPrice: source.manualPrice,
      loadingPrice: source.loadingPrice,
      priceSource: source.priceSource || "session_cache",
    });
    added += 1;
  }
  if (!added) {
    showToast(`材料已满 ${max} 件`);
    return;
  }
  renderSlots();
  renderCurrentSearchResults();
  showToast(added > 1 ? `已复制 ${added} 件同款材料` : "已复制 1 件材料");
}

async function refreshSlotPrice(index) {
  const slot = STATE.slots[index];
  if (!slot) return;
  slot.loadingPrice = true;
  slot.manualPrice = false;
  renderSlots();
  try {
    await hydrateSlotsPrice(slot.marketHash, true);
    showToast("市场价已刷新");
  } catch (error) {
    markSlotPriceMissing(slot, error.message);
    showToast(error.message);
  } finally {
    renderSlots();
  }
}

function marketHashForSkin(skin, wearKey, stattrak = false) {
  const prefix = skin.is_souvenir ? "Souvenir " : "";
  const statPrefix = !skin.is_souvenir && stattrak ? "StatTrak™ " : "";
  return `${prefix}${statPrefix}${skin.market_hash_base} (${wearKey})`;
}

function platformLabel(platform) {
  const labels = {
    buff: "BUFF",
    yyyp: "悠悠有品",
    c5: "C5",
    igxe: "IGXE",
    eco: "ECO",
    steam: "Steam",
    market: "市场",
    best: "市场",
  };
  return labels[String(platform || "").toLowerCase()] || platform || "市场";
}

function priceSourceLabel(source, platform) {
  const label = platformLabel(platform);
  if (source === "csqaq_live") return `CSQAQ · ${label}`;
  if (source === "csqaq_live_alias" || source === "csqaq_live_exact_alias") return `CSQAQ精确 · ${label}`;
  if (source === "csqaq_detail") return `详情页 · ${label}`;
  if (source === "quote_cache") return `缓存 · ${label}`;
  if (source === "session_cache") return `本次缓存 · ${label}`;
  if (source === "refresh") return `已刷新 · ${label}`;
  if (source === "scan_opportunity") return `机会扫描 · ${label}`;
  if (source === "container_price") return "收藏品参考价";
  if (source === "missing_live_price") return "未取到实时市场价，请手动填价";
  return `市场价 · ${label}`;
}

async function evaluateCurrentRecipe() {
  const max = Number($("#contractSelect").value) || 10;
  if (STATE.slots.length < max) {
    showToast(`还缺 ${max - STATE.slots.length} 件材料`);
    return;
  }
  const incompatible = STATE.slots.find((slot) => !canUseSkinForSlot(slot.skin, slot.stattrak).ok);
  if (incompatible) {
    showToast("当前材料组合不满足同稀有度、同 StatTrak 类型规则");
    return;
  }
  const invalid = STATE.slots.find((slot) => !Number.isFinite(Number(slot.price)) || Number(slot.price) <= 0);
  if (invalid) {
    showToast("请先为所有材料填写买入价");
    return;
  }
  const button = $("#evaluateBtn");
  button.disabled = true;
  button.textContent = "评估中...";
  $("#evalEmpty").style.display = "none";
  $("#evalResult").innerHTML = '<div class="empty-state">正在计算产物概率、T+7 预测和风险指标...</div>';
  try {
    const result = await api("/api/live/evaluate", {
      method: "POST",
      body: JSON.stringify({
        recipe_id: "custom_live",
        risk_level: $("#riskSelect").value,
        auto_fetch: true,
        input_items: STATE.slots.map((slot) => ({
          skin_id: slot.skin.id,
          float_value: Number(slot.float),
          buy_price: Number(slot.price),
          platform: "best",
          stattrak: Boolean(slot.stattrak),
          liquidity: Number(slot.liquidity || 0),
        })),
      }),
    });
    renderEvaluation(result, $("#evalResult"));
  } catch (error) {
    $("#evalResult").innerHTML = `<div class="empty-state">评估失败：${esc(error.message)}</div>`;
    showToast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "重新评估";
  }
}

function renderEvaluation(result, container) {
  const risk = result.risk || {};
  const tm = result.trading_metrics || {};
  const fd = result.factor_decomposition || {};
  const floatDiag = result.float_diagnostics || {};
  const recommendation = result.trading_recommendation || "暂无建议";
  const recoClass = recommendation.includes("强烈推荐") ? "strong-buy" : recommendation.includes("推荐执行") ? "buy" : recommendation.includes("可以考虑") || recommendation.includes("谨慎") ? "hold" : "sell";
  const successRate = tm.profit_probability ?? tm.ev_probability ?? tm.win_probability;
  const plainVerdict = result.t7_profit > 0
    ? `按 T+7 中位预测，这组材料预计盈利 ¥${money(result.t7_profit)}。`
    : `按 T+7 中位预测，这组材料预计亏损 ¥${money(Math.abs(result.t7_profit || 0))}。`;
  const plainCards = [
    ["预测成功率", pct(successRate), successRate >= 0.6 ? "good" : successRate >= 0.4 ? "warn" : "bad", "产物净值高于成本的概率"],
    ["预计赚亏", `¥${money(result.t7_profit)}`, result.t7_profit >= 0 ? "good" : "bad", "扣除平台费与流动性折价后的 T+7 期望"],
    ["亏损概率", pct(tm.loss_probability), tm.loss_probability <= 0.35 ? "good" : tm.loss_probability <= 0.65 ? "warn" : "bad", "出现负收益结果的概率"],
    ["模型把握", pct(tm.model_confidence ?? risk.model_confidence), (tm.model_confidence ?? risk.model_confidence) >= 0.7 ? "good" : "warn", "历史样本与预测区间给出的可信度"],
  ];
  const kpis = [
    ["总成本", `¥${money(result.total_cost)}`, ""],
    ["当前 EV", `¥${money(result.static_ev)}`, result.static_roi >= 0 ? "good" : "bad"],
    ["T+7 EV", `¥${money(result.t7_ev)}`, result.t7_roi >= 0 ? "good" : "bad"],
    ["T+7 ROI", pct(result.t7_roi), result.t7_roi >= 0 ? "good" : "bad"],
    ["Alpha", pct(tm.alpha_return), tm.alpha_return >= 0 ? "good" : "bad"],
    ["Sharpe", num(tm.sharpe_ratio), tm.sharpe_ratio >= 1 ? "good" : tm.sharpe_ratio >= 0.5 ? "warn" : "bad"],
    ["亏损概率", pct(tm.loss_probability), tm.loss_probability < 0.3 ? "good" : tm.loss_probability < 0.6 ? "warn" : "bad"],
    ["VaR 95", `¥${money(tm.var_95)}`, "warn"],
    ["CVaR 95", `¥${money(tm.cvar_95)}`, "warn"],
    ["最坏结果", `¥${money(risk.worst_loss)}`, "bad"],
    ["保守 EV", `¥${money(result.conservative_t7_ev)}`, "warn"],
    ["乐观 EV", `¥${money(result.optimistic_t7_ev)}`, "good"],
  ];
  const factors = [
    ["市场 Beta", fd.market_beta],
    ["动量", fd.momentum],
    ["反转", fd.reversal],
    ["波动率", fd.volatility],
    ["流动性", fd.liquidity],
    ["价差", fd.spread],
  ];
  container.innerHTML = `<div class="algo-eval">
    <div class="algo-reco ${recoClass}">
      <div class="algo-reco-title">交易建议</div>
      <div class="algo-reco-text">${esc(recommendation)}</div>
      <div>${esc(plainVerdict)} 模型置信度 ${pct(tm.model_confidence ?? risk.model_confidence)}</div>
    </div>
    <div class="plain-summary">${plainCards.map(([label, value, cls, help]) => `
      <div class="plain-card ${cls}">
        <span>${label}</span>
        <strong>${value}</strong>
        <small>${help}</small>
      </div>
    `).join("")}</div>
    <div class="eval-kpi-row">${kpis.map(([label, value, cls]) => `<div class="kpi kpi-${cls}"><div class="kpi-val">${value}</div><div class="kpi-label">${label}</div></div>`).join("")}</div>
    <div class="eval-risk-strip">
      <span>流动性: ${esc(risk.liquidity_risk || "-")}</span>
      <span>磨损风险: ${esc(risk.float_edge_risk || "-")}</span>
      <span>数据质量: ${esc(risk.data_quality_risk || "-")}</span>
      <span>垃圾结果: ${pct(tm.junk_ratio ?? risk.junk_ratio)}</span>
      <span>产物集中度: ${pct(tm.concentration ?? risk.concentration)}</span>
      <span>平均归一化磨损: ${num(floatDiag.avg_normalized_float, 4)}</span>
    </div>
    <div class="algo-section"><h3>因子分解</h3><div class="eval-factors">${factors.map(([label, value]) => `<span><strong>${label}</strong> ${pct(value)}</span>`).join("")}</div></div>
    ${renderOutcomesTable(result)}
  </div>`;
  animateIn("#evalResult .kpi, #evalResult .algo-section", 18);
}

function renderOutcomesTable(result) {
  if (!result.outcomes?.length) return "";
  return `<div class="algo-section"><h3>产物明细 (${result.outcomes.length} 种)</h3>
    <div class="table-wrap"><table><thead><tr><th>产物</th><th>概率</th><th>磨损</th><th>当前价</th><th>P05</th><th>P50</th><th>P95</th><th>净T+7</th><th>单产物损益</th></tr></thead>
    <tbody>${result.outcomes.map((outcome) => {
      const profit = Number(outcome.net_t7_value || 0) - Number(result.total_cost || 0);
      return `<tr>
        <td><div class="asset-row">${outcome.image_url ? `<img src="${esc(outcome.image_url)}" class="asset-thumb" />` : '<div class="asset-thumb empty"></div>'}<div><div>${esc(outcome.localized_name || outcome.market_hash_name)}</div><div class="muted">${esc(outcome.market_hash_name)}</div></div></div></td>
        <td>${pct(outcome.probability)}</td>
        <td>${num(outcome.output_float, 5)}<br><span class="muted">${esc(WEAR_CN[outcome.wear] || outcome.wear || "")}</span></td>
        <td>¥${money(outcome.current_price)}</td>
        <td>¥${money(outcome.t7_prediction?.p05)}</td>
        <td>¥${money(outcome.t7_prediction?.p50)}</td>
        <td>¥${money(outcome.t7_prediction?.p95)}</td>
        <td>¥${money(outcome.net_t7_value)}</td>
        <td class="${profit >= 0 ? "good" : "bad"}">¥${money(profit)}</td>
      </tr>`;
    }).join("")}</tbody></table></div></div>`;
}

function renderModelReport() {
  const report = STATE.modelReport;
  if (!report) return;
  const rawHistory = report.raw_history || {};
  const featureFrame = report.feature_frame || {};
  $("#reportMetrics").innerHTML = [
    ["原始历史", rawHistory.rows || "-"],
    ["历史饰品", rawHistory.symbols || "-"],
    ["T+7特征样本", featureFrame.rows || "-"],
    ["训练样本", report.train_rows],
    ["测试样本", report.test_rows],
    ["覆盖饰品", report.symbols],
    ["MAE", pct(report.mae)],
    ["RMSE", pct(report.rmse)],
    ["方向命中率", pct(report.direction_accuracy)],
    ["Alpha 命中", pct(report.alpha_direction)],
    ["Spearman IC", num(report.spearman_ic, 4)],
    ["ICIR", num(report.icir, 2)],
    ["90%覆盖率", pct(report.interval_90_coverage)],
    ["Sharpe", num(report.strategy_sharpe, 2)],
    ["最大回撤", pct(report.strategy_max_dd)],
  ].map(([label, value]) => `<div class="metric-card"><div class="metric-label">${label}</div><div class="metric-value">${esc(value)}</div></div>`).join("");

  $("#reportBacktest").innerHTML = `<p>模式：${esc(report.mode)}；模型：${report.model_available ? "已加载" : "未加载"}；Top10 命中：${pct(report.top10_hit)}；Top20 命中：${pct(report.top20_hit)}；策略交易率：${pct(report.trade_rate)}</p>`;
  renderPaperSummary(report);
  renderReportCharts();
  renderFeatureImportance(report.feature_importance || {});
  renderGroups(report.groups || {});
}

function renderPaperSummary(report) {
  const paper = report.paper_ready || {};
  const prediction = paper.prediction || {};
  const strategy = paper.ranking_strategy || {};
  const sample = paper.sample || {};
  const limitations = report.limitations || [];
  const refs = report.references || [];
  $("#paperSummary").innerHTML = `
    <div class="paper-grid">
      <div><strong>样本窗口</strong><span>${esc(sample.train_window?.[0] || "-")} → ${esc(sample.test_window?.[1] || "-")}</span></div>
      <div><strong>IC / ICIR</strong><span>${num(prediction.spearman_ic, 4)} / ${num(prediction.icir, 2)}</span></div>
      <div><strong>Top10收益</strong><span>${pct(strategy.top10_avg_return)}</span></div>
      <div><strong>策略Sharpe</strong><span>${num(strategy.strategy_sharpe, 2)}</span></div>
    </div>
    <div class="paper-notes">${limitations.slice(0, 4).map((note) => `<p>${esc(note)}</p>`).join("")}</div>
    <div class="paper-refs">${refs.map((ref) => `<a href="${esc(ref.url)}" target="_blank">${esc(ref.authors)} · ${esc(ref.venue)}</a>`).join("")}</div>
  `;
}

async function renderReportCharts() {
  const container = $("#reportCharts");
  container.innerHTML = '<p class="muted">加载图表中...</p>';
  try {
    const data = await api("/api/model/charts");
    const charts = data.charts || {};
    container.innerHTML = Object.entries(charts).slice(0, 8).map(([name, b64]) => `
      <div class="report-chart"><h4>${esc(name)}</h4><img src="data:image/png;base64,${b64}" /></div>
    `).join("") || '<p class="muted">暂无图表。</p>';
  } catch {
    container.innerHTML = '<p class="muted">图表加载失败。</p>';
  }
}

function renderFeatureImportance(importance) {
  $("#reportFeatureImportance").innerHTML = `<table><thead><tr><th>特征</th><th>重要性</th></tr></thead><tbody>${Object.entries(importance).slice(0, 20).map(([name, value]) => `<tr><td>${esc(name)}</td><td>${num(value, 2)}</td></tr>`).join("")}</tbody></table>`;
}

function renderGroups(groups) {
  const liq = groups.liquidity_bucket || {};
  $("#reportGroups").innerHTML = `<table><thead><tr><th>分组</th><th>样本</th><th>MAE</th><th>方向命中</th><th>平均收益</th></tr></thead><tbody>${Object.entries(liq).map(([name, row]) => `<tr><td>${esc(name)}</td><td>${row.n || 0}</td><td>${pct(row.mae)}</td><td>${pct(row.dir_acc)}</td><td>${pct(row.avg_ret)}</td></tr>`).join("")}</tbody></table>`;
}
