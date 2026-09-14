const COLORS = {
  a_sp500: "#5b9fd4",
  b_50_50: "#d4a15b",
  c_bogle_3: "#6fcf97",
};

const SLEEVE_LABEL = {
  us_sp500: "米",
  jp_topix: "日",
  global_bond: "債",
};

const yen = new Intl.NumberFormat("ja-JP", {
  style: "currency",
  currency: "JPY",
  maximumFractionDigits: 0,
});
const pct = (x, d = 1) =>
  x == null || Number.isNaN(x) ? "—" : `${(x * 100).toFixed(d)}%`;

async function loadJson(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(path);
  return res.json();
}

function downsample(points, maxPoints = 800) {
  if (points.length <= maxPoints) return points;
  const step = Math.ceil(points.length / maxPoints);
  const out = [];
  for (let i = 0; i < points.length; i += step) out.push(points[i]);
  const last = points[points.length - 1];
  if (out[out.length - 1] !== last) out.push(last);
  return out;
}

const charts = {};

function lineChart(canvasId, labels, datasets, yTick) {
  if (charts[canvasId]) charts[canvasId].destroy();
  charts[canvasId] = new Chart(document.getElementById(canvasId), {
    type: "line",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { color: "#e8eef4" } },
      },
      scales: {
        x: {
          ticks: { color: "#9aa8b5", maxTicksLimit: 8 },
          grid: { color: "#2a3542" },
        },
        y: {
          ticks: { color: "#9aa8b5", callback: yTick },
          grid: { color: "#2a3542" },
        },
      },
    },
  });
}

function weightsText(w) {
  return Object.entries(w)
    .map(([k, v]) => `${SLEEVE_LABEL[k] || k} ${pct(v, 0)}`)
    .join(" / ");
}

function seriesOnLabels(scenarios, labels, field) {
  return scenarios.map((s) => {
    const map = Object.fromEntries(s.points.map((p) => [p.date, p[field]]));
    return {
      label: s.name,
      data: labels.map((d) => map[d] ?? null),
      borderColor: COLORS[s.id],
      borderWidth: 1.6,
      pointRadius: 0,
      tension: 0.05,
      spanGaps: true,
    };
  });
}

function renderRun(meta, portfolios, fxScen) {
  const is2006 = meta.requestedStart === "2006-09-01";
  document.getElementById("lede").innerHTML = is2006
    ? `<strong>2006-09-01</strong>（休場なら翌共通営業日）に <strong>240万円を一括</strong>し、<strong>2016-08-31</strong>まで放置。債券は <strong>AGG</strong>、日本株は <strong>EWJ</strong>（Yahoo の 1306.T が 2009 以前欠けるため）。2016 ランとは別プロキシです。`
    : `<strong>2016-09-01</strong>（休場なら翌共通営業日）に <strong>240万円を一括</strong>し、以降リバランスせず放置。債券は <strong>BNDX</strong>。`;

  document.getElementById("assumptions").innerHTML = `
    <li>開始（実際）: ${meta.startDate}　終了: ${meta.endDate}　取得日: ${meta.fetchedAt}</li>
    <li>初期額 ${yen.format(meta.initial)}・買ったら放置・NISA 税ゼロの仮想</li>
    <li>ベータ窓: 共通営業日 ${meta.betaWindowDays} 日（足りない期間は null）</li>
    ${(meta.proxyNotes || []).map((n) => `<li>${n}</li>`).join("")}
  `;

  const tbody = document.querySelector("#summary tbody");
  tbody.innerHTML = portfolios.scenarios
    .map((s) => {
      const sm = s.summary;
      return `<tr>
        <td>${s.name}</td>
        <td>${yen.format(sm.value)}</td>
        <td>${yen.format(sm.pnl)}</td>
        <td>${pct(sm.returnSinceStart)}</td>
        <td>${pct(sm.return1y)}</td>
        <td>${pct(sm.return3y)}</td>
        <td>${pct(sm.return5y)}</td>
        <td>${pct(sm.cagr)}</td>
        <td>${pct(sm.maxDrawdown)}</td>
        <td>${sm.beta2y == null ? "—" : sm.beta2y.toFixed(2)}</td>
        <td class="left">${weightsText(sm.weights)}</td>
      </tr>`;
    })
    .join("");

  const fxSection = document.getElementById("fx-section");
  if (fxScen) {
    fxSection.hidden = false;
    const fxTable = document.getElementById("fx-scenarios");
    const rateLabels = fxScen.scenarios[0].results.map((r) =>
      r.isCurrent ? `現在 ${r.fxRate.toFixed(1)}円` : `${r.fxRate.toFixed(0)}円`
    );
    fxTable.querySelector("thead").innerHTML = `<tr><th>シナリオ</th>${rateLabels
      .map((l) => `<th>${l}</th>`)
      .join("")}</tr>`;
    fxTable.querySelector("tbody").innerHTML = fxScen.scenarios
      .map((s) => {
        const cells = s.results
          .map(
            (r) => `<td>${yen.format(r.value)}<br /><span class="fx-ret">${pct(
              r.return
            )}</span></td>`
          )
          .join("");
        return `<tr><td class="left">${s.name}<br /><span class="fx-ret">為替感応度 ${pct(
          s.fxExposure,
          0
        )}</span></td>${cells}</tr>`;
      })
      .join("");
    document.getElementById("fx-notes").innerHTML = fxScen.notes
      .map((n) => `<li>${n}</li>`)
      .join("");
  } else {
    fxSection.hidden = true;
  }

  const labels = downsample(portfolios.scenarios[0].points).map((p) => p.date);
  const betaLabels = downsample(
    portfolios.scenarios[0].points.filter((p) => p.beta_2y != null)
  ).map((p) => p.date);

  lineChart(
    "chart-value",
    labels,
    seriesOnLabels(portfolios.scenarios, labels, "value"),
    (v) => yen.format(v)
  );
  lineChart(
    "chart-dd",
    labels,
    seriesOnLabels(portfolios.scenarios, labels, "drawdown"),
    (v) => pct(v, 0)
  );
  lineChart(
    "chart-beta",
    betaLabels,
    seriesOnLabels(portfolios.scenarios, betaLabels, "beta_2y"),
    (v) => (v == null ? "" : Number(v).toFixed(2))
  );

  document.getElementById("meta-line").textContent =
    `取得日 ${meta.fetchedAt} ／ 期間 ${meta.startDate}〜${meta.endDate} ／ 共通営業日 ${meta.businessDays} 日`;
  document.getElementById("cagr-note").textContent = meta.cagrNote;
  document.getElementById("sources").innerHTML = meta.sources
    .map((s) => `${s.id}: ${s.proxy}（<a href="${s.url}">${s.source}</a>）`)
    .join("<br>");
  document.getElementById("disclaimer").textContent = meta.disclaimer;
}

async function main() {
  const [meta2016, port2016, fxScen, meta2006, port2006] = await Promise.all([
    loadJson("data/meta.json"),
    loadJson("data/portfolios.json"),
    loadJson("data/fx_scenarios.json"),
    loadJson("data/run_2006/meta.json"),
    loadJson("data/run_2006/portfolios.json"),
  ]);

  const runs = {
    2016: { meta: meta2016, portfolios: port2016, fx: fxScen },
    2006: { meta: meta2006, portfolios: port2006, fx: null },
  };

  renderRun(meta2016, port2016, fxScen);

  document.querySelectorAll(".period-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".period-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const run = runs[btn.dataset.run];
      renderRun(run.meta, run.portfolios, run.fx);
    });
  });
}

main().catch((err) => {
  document.body.insertAdjacentHTML(
    "afterbegin",
    `<p class="disclaimer">データ読み込みに失敗しました: ${err}</p>`
  );
});
