const state = {
  catalog: [],
  quotes: [],
  recommendations: [],
  selectedRecipe: null,
};

const viewMeta = {
  recommend: ["配方搜索", "按预算、风险和流动性主动筛选可炼配方。"],
  evaluate: ["炉子评估", "复用同一套规则引擎，评估用户手动输入的一炉材料。"],
  data: ["数据同步", "使用用户自己的 CSQAQ API Key 拉取真实饰品、价格和历史图表。"],
  monitor: ["系统状态", "查看当前缓存、预测器和可用饰品目录。"],
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

document.addEventListener("DOMContentLoaded", async () => {
  wireNavigation();
  wireForms();
  buildMaterialEditor();
  await refreshHealth();
  await loadCatalog();
  await refreshSummary();
  await runRecommendation();
});

function wireNavigation() {
  $$(".nav-tab").forEach((button) => {
    button.addEventListener("click", () => {
      const view = button.dataset.view;
      $$(".nav-tab").forEach((item) => item.classList.remove("active"));
      $$(".view").forEach((item) => item.classList.remove("active"));
      button.classList.add("active");
      $(`#view-${view}`).classList.add("active");
      $("#viewTitle").textContent = viewMeta[view][0];
      $("#viewSubtitle").textContent = viewMeta[view][1];
    });
  });
}

function wireForms() {
  $("#recommendForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    await runRecommendation();
  });

  $("#evaluateForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    await evaluateCustomRecipe();
  });

  $("#fillSampleBtn").addEventListener("click", fillSampleMaterials);

  $("#credentialForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    await testCredentials();
  });

  $("#syncForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    await syncContainer();
  });

  $("#syncHistoryBtn").addEventListener("click", syncHistories);
  $("#bindIpBtn").addEventListener("click", bindCurrentIp);
  $("#refreshSummaryBtn").addEventListener("click", refreshSummary);
  $("#reloadCatalogBtn").addEventListener("click", loadCatalog);
}

async function refreshHealth() {
  try {
    await request("/health");
    $("#apiStatusDot").classList.add("ok");
    $("#apiStatusText").textContent = "API 在线";
  } catch (error) {
    $("#apiStatusDot").classList.add("bad");
    $("#apiStatusText").textContent = "API 异常";
  }
}

async function refreshSummary() {
  try {
    const summary = await request("/api/storage/summary");
    renderMetrics(summary);
  } catch (error) {
    showToast(error.message);
  }
}

async function loadCatalog() {
  try {
    const data = await request("/api/catalog");
    state.catalog = data.skins || [];
    state.quotes = data.quotes || [];
    renderCatalog();
    refreshMaterialOptions();
  } catch (error) {
    showToast(error.message);
  }
}

async function runRecommendation() {
  const payload = formPayload("#recommendForm", {
    budget: "number",
    min_roi: "number",
    max_loss_probability: "number",
    min_liquidity: "number",
    limit: "number",
    allow_special: "boolean",
    enable_float_targeting: "boolean",
    stattrak: "boolean",
  });
  $("#recommendCount").textContent = "计算中";
  try {
    const result = await request("/api/recommendations/search", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    state.recommendations = result.items || [];
    state.selectedRecipe = state.recommendations[0] || null;
    $("#recommendCount").textContent = `${result.count || 0} 个结果`;
    renderRecommendations();
    renderRecipeDetail(state.selectedRecipe, "#recipeDetail");
  } catch (error) {
    $("#recommendCount").textContent = "搜索失败";
    showToast(error.message);
  }
}

function renderRecommendations() {
  const list = $("#recommendList");
  if (!state.recommendations.length) {
    list.innerHTML = `<div class="empty-state">没有符合条件的配方。降低 ROI、风险或流动性限制再试。</div>`;
    return;
  }

  list.innerHTML = state.recommendations
    .map((item, index) => {
      const risk = item.risk || {};
      return `
        <article class="recipe-row ${index === 0 ? "active" : ""}" data-index="${index}">
          <div class="recipe-row-top">
            <div>
              <div class="recipe-name">${escapeHtml(item.recipe_id)}</div>
              <div class="muted">${escapeHtml(item.kind)} · 成本 ${money(item.total_cost)}</div>
            </div>
            <span class="badge ${item.t7_roi >= 0 ? "good" : "risk"}">${pct(item.t7_roi)} ROI</span>
          </div>
          <div class="metric-row">
            <span>动态收益 ${money(item.t7_profit)}</span>
            <span>亏损概率 ${pct(risk.p_loss)}</span>
            <span>VaR ${money(risk.var_95)}</span>
          </div>
        </article>
      `;
    })
    .join("");

  $$(".recipe-row").forEach((row) => {
    row.addEventListener("click", () => {
      $$(".recipe-row").forEach((item) => item.classList.remove("active"));
      row.classList.add("active");
      state.selectedRecipe = state.recommendations[Number(row.dataset.index)];
      renderRecipeDetail(state.selectedRecipe, "#recipeDetail");
    });
  });
}

function renderRecipeDetail(recipe, selector) {
  const target = $(selector);
  if (!recipe) {
    target.innerHTML = `<div class="empty-state">暂无可展示配方。</div>`;
    return;
  }
  const risk = recipe.risk || {};
  target.innerHTML = `
    <div class="panel-header">
      <div>
        <h2>${escapeHtml(recipe.recipe_id)}</h2>
        <p class="muted">${escapeHtml(recipe.kind)} · score ${num(recipe.score)}</p>
      </div>
      <span class="badge ${risk.liquidity_risk === "high" ? "risk" : "good"}">流动性 ${escapeHtml(risk.liquidity_risk)}</span>
    </div>
    <div class="kpi-grid">
      ${kpi("总成本", money(recipe.total_cost))}
      ${kpi("静态 EV", money(recipe.static_ev))}
      ${kpi("T+7 EV", money(recipe.t7_ev))}
      ${kpi("T+7 ROI", pct(recipe.t7_roi))}
      ${kpi("亏损概率", pct(risk.p_loss))}
      ${kpi("最差亏损", money(risk.worst_loss))}
      ${kpi("VaR 95", money(risk.var_95))}
      ${kpi("CVaR 95", money(risk.cvar_95))}
    </div>
    <div class="detail-grid" style="margin-top: 16px;">
      <div>
        <h3>材料</h3>
        <div class="outcome-bars">
          ${(recipe.materials || [])
            .slice(0, 10)
            .map(
              (item) => `
                <div class="metric-row">
                  <span>${escapeHtml(item.market_hash_base)}</span>
                  <span>${num(item.float_value, 4)} · ${money(item.buy_price)}</span>
                </div>
              `,
            )
            .join("")}
        </div>
      </div>
      <div>
        <h3>产物分布</h3>
        <div class="outcome-bars">
          ${(recipe.outcomes || [])
            .map(
              (item) => `
                <div class="outcome-bar">
                  <div class="metric-row">
                    <span>${escapeHtml(item.market_hash_name)}</span>
                    <span>${pct(item.probability)} · T+7 ${money(item.t7_prediction?.p50)}</span>
                  </div>
                  <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, item.probability * 100)}%"></div></div>
                  <div class="muted">float ${num(item.output_float, 5)} · ${escapeHtml(item.wear)} · 当前 ${money(item.current_price)}</div>
                </div>
              `,
            )
            .join("")}
        </div>
      </div>
    </div>
  `;
}

function buildMaterialEditor() {
  const editor = $("#materialEditor");
  editor.innerHTML = Array.from({ length: 10 })
    .map(
      (_, index) => `
        <div class="material-row">
          <select name="skin_id_${index}" class="material-skin"></select>
          <input name="float_${index}" type="number" step="0.0001" value="0.04" title="材料磨损" />
          <input name="price_${index}" type="number" step="0.01" value="0.64" title="买入价格" />
        </div>
      `,
    )
    .join("");
}

function refreshMaterialOptions() {
  const options = state.catalog
    .map((skin) => `<option value="${escapeAttr(skin.id)}">${escapeHtml(skin.market_hash_base)} · ${escapeHtml(skin.rarity)}</option>`)
    .join("");
  $$(".material-skin").forEach((select) => {
    select.innerHTML = options;
  });
}

function fillSampleMaterials() {
  const candidate = state.catalog.find((skin) => skin.rarity === "restricted") || state.catalog[0];
  if (!candidate) return;
  $$(".material-skin").forEach((select) => {
    select.value = candidate.id;
  });
  showToast("已填入样例材料");
}

async function evaluateCustomRecipe() {
  const form = $("#evaluateForm");
  const riskLevel = new FormData(form).get("risk_level");
  const materials = Array.from({ length: 10 }).map((_, index) => ({
    skin_id: form[`skin_id_${index}`].value,
    float_value: Number(form[`float_${index}`].value),
    buy_price: Number(form[`price_${index}`].value),
    platform: "buff",
    stattrak: false,
    liquidity: 0,
  }));

  try {
    const result = await request("/api/recipes/evaluate", {
      method: "POST",
      body: JSON.stringify({
        recipe_id: "custom-ui",
        risk_level: riskLevel,
        materials,
      }),
    });
    renderRecipeDetail(result, "#evaluationResult");
  } catch (error) {
    showToast(error.message);
  }
}

async function testCredentials() {
  const payload = credentialPayload();
  payload.sample_market_hash_name = new FormData($("#credentialForm")).get("sample_market_hash_name");
  $("#credentialResponse").textContent = "测试中...";
  try {
    const result = await request("/api/csqaq/credentials/test", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    $("#credentialResponse").textContent = JSON.stringify(result, null, 2);
  } catch (error) {
    $("#credentialResponse").textContent = error.message;
  }
}

async function bindCurrentIp() {
  const payload = credentialPayload().credentials;
  $("#credentialResponse").textContent = "绑定中...";
  try {
    const result = await request("/api/csqaq/bind-local-ip", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    $("#credentialResponse").textContent = JSON.stringify(result, null, 2);
  } catch (error) {
    $("#credentialResponse").textContent = error.message;
  }
}

async function syncContainer() {
  const syncForm = new FormData($("#syncForm"));
  const payload = {
    ...credentialPayload(),
    container_id: Number(syncForm.get("container_id")),
    detail_limit: Number(syncForm.get("detail_limit")),
    platform: syncForm.get("platform"),
  };
  $("#syncResponse").textContent = "同步中，CSQAQ 限频 1 次/秒，请稍等...";
  try {
    const result = await request("/api/csqaq/sync/container", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    $("#syncResponse").textContent = JSON.stringify(result, null, 2);
    await refreshSummary();
    await loadCatalog();
  } catch (error) {
    $("#syncResponse").textContent = error.message;
  }
}

async function syncHistories() {
  const syncForm = new FormData($("#syncForm"));
  const payload = {
    ...credentialPayload(),
    limit: Number(syncForm.get("detail_limit")),
    period: "90",
    platform: syncForm.get("platform"),
  };
  $("#syncResponse").textContent = "同步历史价格中...";
  try {
    const result = await request("/api/csqaq/sync/histories", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    $("#syncResponse").textContent = JSON.stringify(result, null, 2);
  } catch (error) {
    $("#syncResponse").textContent = error.message;
  }
}

function credentialPayload() {
  const form = new FormData($("#credentialForm"));
  const apiKey = String(form.get("api_key") || "").trim();
  const whitelistIp = String(form.get("whitelist_ip") || "").trim();
  if (!apiKey) return {};
  return {
    credentials: {
      api_key: apiKey,
      whitelist_ip: whitelistIp || null,
    },
  };
}

function renderMetrics(summary) {
  $("#metricGrid").innerHTML = [
    metric("饰品模板", summary.skins),
    metric("收藏品", summary.collections),
    metric("最新报价", summary.latest_quotes),
    metric("预测器", summary.predictor),
  ].join("");
}

function renderCatalog() {
  const rows = state.catalog.slice(0, 200);
  $("#catalogTable").innerHTML = rows
    .map(
      (skin) => `
        <tr>
          <td>${escapeHtml(skin.market_hash_base)}</td>
          <td>${escapeHtml(skin.collection)}</td>
          <td>${escapeHtml(skin.rarity)}</td>
          <td>${num(skin.min_float, 3)} - ${num(skin.max_float, 3)}</td>
        </tr>
      `,
    )
    .join("");
}

function formPayload(selector, types) {
  const form = $(selector);
  const data = new FormData(form);
  const payload = {};
  for (const [key, value] of data.entries()) {
    payload[key] = value;
  }
  for (const [key, type] of Object.entries(types)) {
    if (type === "number") payload[key] = Number(payload[key] ?? 0);
    if (type === "boolean") payload[key] = Boolean(data.get(key));
  }
  return payload;
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const text = await response.text();
  const payload = text ? JSON.parse(text) : {};
  if (!response.ok) {
    throw new Error(payload.detail || response.statusText);
  }
  return payload;
}

function metric(label, value) {
  return `<div class="metric-card"><div class="metric-label">${label}</div><div class="metric-value">${escapeHtml(String(value ?? "-"))}</div></div>`;
}

function kpi(label, value) {
  return `<div class="kpi"><div class="kpi-label">${label}</div><div class="kpi-value">${escapeHtml(String(value))}</div></div>`;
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

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttr(value) {
  return escapeHtml(value).replaceAll("`", "&#096;");
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  window.setTimeout(() => toast.classList.remove("show"), 3000);
}
