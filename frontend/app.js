let snapshot = null;
let refreshTimer = null;
let countdownTimer = null;
let nextRefreshAt = 0;

const $ = (id) => document.getElementById(id);

const TEAM_NAMES = {
  "Algeria": "阿尔及利亚",
  "Argentina": "阿根廷",
  "Australia": "澳大利亚",
  "Austria": "奥地利",
  "Belgium": "比利时",
  "Bosnia and Herzegovina": "波黑",
  "Brazil": "巴西",
  "Cabo Verde": "佛得角",
  "Canada": "加拿大",
  "Colombia": "哥伦比亚",
  "Congo DR": "刚果民主共和国",
  "Cote d'Ivoire": "科特迪瓦",
  "Croatia": "克罗地亚",
  "Curacao": "库拉索",
  "Czechia": "捷克",
  "Ecuador": "厄瓜多尔",
  "Egypt": "埃及",
  "England": "英格兰",
  "France": "法国",
  "Germany": "德国",
  "Ghana": "加纳",
  "Haiti": "海地",
  "IR Iran": "伊朗",
  "Iraq": "伊拉克",
  "Japan": "日本",
  "Jordan": "约旦",
  "Korea Republic": "韩国",
  "Mexico": "墨西哥",
  "Morocco": "摩洛哥",
  "Netherlands": "荷兰",
  "New Zealand": "新西兰",
  "Norway": "挪威",
  "Panama": "巴拿马",
  "Paraguay": "巴拉圭",
  "Portugal": "葡萄牙",
  "Qatar": "卡塔尔",
  "Saudi Arabia": "沙特阿拉伯",
  "Scotland": "苏格兰",
  "Senegal": "塞内加尔",
  "South Africa": "南非",
  "Spain": "西班牙",
  "Sweden": "瑞典",
  "Switzerland": "瑞士",
  "Tunisia": "突尼斯",
  "Turkiye": "土耳其",
  "USA": "美国",
  "Uruguay": "乌拉圭",
  "Uzbekistan": "乌兹别克斯坦",
};

const VENUE_NAMES = {
  "Atlanta Stadium, Atlanta": "亚特兰大体育场，亚特兰大",
  "BC Place Vancouver, Vancouver": "温哥华 BC Place，温哥华",
  "Boston Stadium, Boston": "波士顿体育场，波士顿",
  "Dallas Stadium, Dallas": "达拉斯体育场，达拉斯",
  "Guadalajara Stadium, Guadalajara": "瓜达拉哈拉体育场，瓜达拉哈拉",
  "Houston Stadium, Houston": "休斯敦体育场，休斯敦",
  "Kansas City Stadium, Kansas City": "堪萨斯城体育场，堪萨斯城",
  "Los Angeles Stadium, Los Angeles": "洛杉矶体育场，洛杉矶",
  "Mexico City Stadium, Mexico City": "墨西哥城体育场，墨西哥城",
  "Miami Stadium, Miami": "迈阿密体育场，迈阿密",
  "Monterrey Stadium, Monterrey": "蒙特雷体育场，蒙特雷",
  "New York/New Jersey Stadium, New Jersey": "纽约/新泽西体育场，新泽西",
  "Philadelphia Stadium, Philadelphia": "费城体育场，费城",
  "San Francisco Bay Area Stadium, San Francisco Bay Area": "旧金山湾区体育场，旧金山湾区",
  "Seattle Stadium, Seattle": "西雅图体育场，西雅图",
  "Toronto Stadium, Toronto": "多伦多体育场，多伦多",
};

function teamName(name) {
  return TEAM_NAMES[name] || name;
}

function venueName(name) {
  return VENUE_NAMES[name] || name;
}

function matchTitle(match) {
  return `${teamName(match.home)} 对阵 ${teamName(match.away)}`;
}

function matchTime(match) {
  return `${match.date_et} ${match.time_et}（美东）`;
}

function shortMatchTime(match) {
  return `${match.date_et}<br>${match.time_et} 美东`;
}

function syncTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false, timeZoneName: "short" });
}

function searchText(match) {
  return `${match.home} ${match.away} ${teamName(match.home)} ${teamName(match.away)}`.toLowerCase();
}

function maxOutcome(match) {
  return Math.max(
    Number(match.home_win_pct),
    Number(match.draw_pct),
    Number(match.away_win_pct)
  );
}

function tendency(match) {
  const value = maxOutcome(match);
  if (value >= 65) return "强倾向";
  if (value >= 52) return "中倾向";
  return "开放局";
}

function totalXg(match) {
  return Number(match.home_xg) + Number(match.away_xg);
}

function topScores(match) {
  return (match.top_scores || [])
    .map((item) => `${item.score} ${item.probability_pct}%`)
    .join(", ");
}

function filteredMatches() {
  const search = $("search").value.trim().toLowerCase();
  const group = $("groupFilter").value;
  const mode = $("modeFilter").value;
  return snapshot.matches.filter((match) => {
    if (search && !searchText(match).includes(search)) return false;
    if (group && match.group !== group) return false;
    if (mode === "live" && !match.live.matched) return false;
    if (mode === "open" && tendency(match) !== "开放局") return false;
    if (mode === "strong" && tendency(match) !== "强倾向") return false;
    return true;
  });
}

function fillGroups() {
  const select = $("groupFilter");
  if (select.options.length > 1 || !snapshot) return;
  const groups = [...new Set(snapshot.matches.map((match) => match.group))].sort();
  groups.forEach((group) => select.add(new Option(`${group} 组`, group)));
}

function renderKpis() {
  const matches = snapshot.matches;
  const totalXgValue = matches.reduce((sum, match) => sum + totalXg(match), 0);
  const liveMatches = matches.filter((match) => match.live.matched).length;
  const liveEvents = Number(snapshot.live_event_count || 0);
  $("syncStatus").textContent = `后台同步 ${syncTime(snapshot.updated_at_utc)} ｜ 每 ${snapshot.sync_interval_seconds || 60} 秒`;
  $("sourceStatus").textContent = liveMatches
    ? `实时源事件 ${liveEvents} ｜ 匹配 ${liveMatches} 场`
    : `实时源事件 ${liveEvents} ｜ 预测底盘`;
  $("sourceStatus").classList.toggle("offline", liveMatches === 0);
  $("statMatches").textContent = matches.length;
  $("statLive").textContent = liveMatches;
  $("statStrong").textContent = matches.filter((match) => tendency(match) === "强倾向").length;
  $("statMedium").textContent = matches.filter((match) => tendency(match) === "中倾向").length;
  $("statOpen").textContent = matches.filter((match) => tendency(match) === "开放局").length;
  $("statXg").textContent = matches.length ? (totalXgValue / matches.length).toFixed(2) : "0.00";
}

function refreshIntervalMs() {
  return Math.max(10, Number(snapshot?.sync_interval_seconds || 60)) * 1000;
}

function updateRefreshCountdown() {
  if (!nextRefreshAt) {
    $("refreshCountdown").textContent = "下次刷新 --";
    return;
  }
  const seconds = Math.max(0, Math.ceil((nextRefreshAt - Date.now()) / 1000));
  $("refreshCountdown").textContent = `下次刷新 ${seconds} 秒`;
}

function scheduleAutoRefresh() {
  clearTimeout(refreshTimer);
  clearInterval(countdownTimer);
  nextRefreshAt = Date.now() + refreshIntervalMs();
  updateRefreshCountdown();
  countdownTimer = setInterval(updateRefreshCountdown, 1000);
  refreshTimer = setTimeout(() => loadSnapshot(false), refreshIntervalMs());
}

function renderGroupBoard(matches) {
  const groups = [...new Set(matches.map((match) => match.group))].sort();
  $("groupBoard").innerHTML = groups.map((group) => {
    const rows = matches.filter((match) => match.group === group);
    const teams = [...new Set(rows.flatMap((match) => [match.home, match.away]))];
    const teamPower = teams.map((team) => {
      const related = rows.filter((match) => match.home === team || match.away === team);
      const avgWin = related.reduce((sum, match) => {
        if (match.home === team) return sum + Number(match.home_win_pct);
        return sum + Number(match.away_win_pct);
      }, 0) / related.length;
      return { team, avgWin };
    }).sort((a, b) => b.avgWin - a.avgWin);
    const leader = teamPower[0];
    return `
      <article class="group-card">
        <header><strong>${group} 组</strong><span>${teamName(leader.team)}</span></header>
        ${teamPower.map((item) => `
          <div>
            <div class="muted">${teamName(item.team)} ${item.avgWin.toFixed(0)}%</div>
            <div class="bar"><span style="width:${Math.max(8, item.avgWin)}%"></span></div>
          </div>
        `).join("")}
      </article>
    `;
  }).join("") || "<p class='muted'>没有可展示的小组数据</p>";
}

function renderFeatured(matches) {
  const featured = [...matches].sort((a, b) => {
    const liveDelta = Number(b.live.matched) - Number(a.live.matched);
    if (liveDelta) return liveDelta;
    return maxOutcome(b) - maxOutcome(a);
  })[0];
  if (!featured) {
    $("featuredMatch").innerHTML = "<p class='muted'>没有符合条件的比赛</p>";
    return;
  }
  const liveText = featured.live.matched
    ? `<span class="pill live">实时 ${featured.live.home_score}-${featured.live.away_score}</span>`
    : `<span class="pill">${tendency(featured)}</span>`;
  $("featuredMatch").innerHTML = `
    <div class="featured-teams">
      <div class="team-name">${teamName(featured.home)}</div>
      <div class="big-score">${featured.predicted_score}</div>
      <div class="team-name">${teamName(featured.away)}</div>
    </div>
    <div class="metric-row">
      <div class="metric">主胜<strong>${featured.home_win_pct}%</strong></div>
      <div class="metric">平局<strong>${featured.draw_pct}%</strong></div>
      <div class="metric">客胜<strong>${featured.away_win_pct}%</strong></div>
    </div>
    <p class="muted" style="margin-top:12px">${featured.date_et} ${featured.time_et} ｜ ${venueName(featured.venue)} ｜ 预期进球 ${featured.home_xg}-${featured.away_xg} ｜ ${topScores(featured)} ${liveText}</p>
  `;
}

function renderTimeline(matches) {
  $("timeline").innerHTML = matches.slice(0, 8).map((match) => `
    <article class="timeline-card ${match.live.matched ? "live" : ""}">
      <div class="muted">${shortMatchTime(match)}</div>
      <div><strong>${matchTitle(match)}</strong><br><span class="muted">${match.group} 组 ｜ ${tendency(match)}</span></div>
      <div class="score">${match.predicted_score}</div>
    </article>
  `).join("") || "<p class='muted empty-state'>当前筛选没有赛程</p>";
}

function renderRankings(matches) {
  const strong = [...matches].sort((a, b) => maxOutcome(b) - maxOutcome(a)).slice(0, 6);
  const open = [...matches].sort((a, b) => maxOutcome(a) - maxOutcome(b)).slice(0, 6);
  const upsets = [...matches]
    .filter((match) => Number(match.away_win_pct) >= 34 || Number(match.draw_pct) >= 29)
    .sort((a, b) => (Number(b.away_win_pct) + Number(b.draw_pct)) - (Number(a.away_win_pct) + Number(a.draw_pct)))
    .slice(0, 6);
  $("strongList").innerHTML = renderRankList(strong);
  $("openList").innerHTML = renderRankList(open);
  $("upsetList").innerHTML = renderRankList(upsets);
}

function renderRankList(matches) {
  if (!matches.length) {
    return "<p class='muted empty-state'>暂无匹配比赛</p>";
  }
  return `<div class="rank-list">${matches.map(rankItem).join("")}</div>`;
}

function rankItem(match) {
  return `
    <article class="rank-item">
      <div><strong>${matchTitle(match)}</strong></div>
      <div class="muted">${matchTime(match)} ｜ ${match.predicted_score} ｜ 主胜 ${match.home_win_pct}% / 平局 ${match.draw_pct}% / 客胜 ${match.away_win_pct}%</div>
    </article>
  `;
}

function renderTable(matches) {
  $("rowCount").textContent = `${matches.length} 场`;
  if (!matches.length) {
    $("matchTable").innerHTML = "<p class='muted empty-state'>没有符合当前筛选条件的比赛</p>";
    return;
  }
  $("matchTable").innerHTML = `
    <table>
      <thead>
        <tr>
          <th>场次</th><th>时间</th><th>组</th><th>比赛</th><th>预测</th><th>概率</th><th>候选比分</th><th>实时</th>
        </tr>
      </thead>
      <tbody>
        ${matches.map((match) => `
          <tr class="${match.live.matched ? "live" : tendency(match) === "开放局" ? "open" : ""}">
            <td>${match.match_no}</td>
            <td>${matchTime(match)}<br><span class="muted">${venueName(match.venue)}</span></td>
            <td>${match.group}</td>
            <td><strong>${teamName(match.home)}</strong><br><span class="muted">对阵 ${teamName(match.away)}</span></td>
            <td><span class="score">${match.predicted_score}</span><br><span class="muted">预期进球 ${match.home_xg}-${match.away_xg}</span></td>
            <td>${match.home_win_pct}% / ${match.draw_pct}% / ${match.away_win_pct}%</td>
            <td>${topScores(match)}</td>
            <td>${match.live.matched ? `<span class="pill live">${match.live.home_score}-${match.live.away_score}</span>` : `<span class="pill ${tendency(match) === "开放局" ? "open" : ""}">${tendency(match)}</span>`}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;
}

function renderAnalytics(matches) {
  $("analyticsCount").textContent = `${matches.length} 场样本`;
  if (!matches.length) {
    ["outcomeChart", "scoreChart", "xgChart", "competitionChart"].forEach((id) => {
      $(id).innerHTML = "<p class='muted empty-state'>暂无样本</p>";
    });
    return;
  }
  renderOutcomeChart(matches);
  renderScoreChart(matches);
  renderXgChart(matches);
  renderCompetitionChart(matches);
}

function renderOutcomeChart(matches) {
  const totals = matches.reduce((acc, match) => {
    acc.home += Number(match.home_win_pct);
    acc.draw += Number(match.draw_pct);
    acc.away += Number(match.away_win_pct);
    return acc;
  }, { home: 0, draw: 0, away: 0 });
  const home = totals.home / matches.length;
  const draw = totals.draw / matches.length;
  const away = totals.away / matches.length;
  const homeStop = `${home.toFixed(1)}%`;
  const drawStop = `${(home + draw).toFixed(1)}%`;
  $("outcomeChart").innerHTML = `
    <div class="donut-wrap">
      <div class="donut" style="--win:${homeStop};--draw:${drawStop}"></div>
      <div class="legend">
        <div class="legend-row"><span><i class="dot win"></i>主胜池</span><strong>${home.toFixed(1)}%</strong></div>
        <div class="legend-row"><span><i class="dot draw"></i>平局池</span><strong>${draw.toFixed(1)}%</strong></div>
        <div class="legend-row"><span><i class="dot away"></i>客胜池</span><strong>${away.toFixed(1)}%</strong></div>
      </div>
    </div>
  `;
}

function renderScoreChart(matches) {
  const counts = new Map();
  matches.forEach((match) => {
    counts.set(match.predicted_score, (counts.get(match.predicted_score) || 0) + 1);
  });
  const rows = [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 7);
  if (!rows.length) {
    $("scoreChart").innerHTML = "<p class='muted empty-state'>暂无比分分布</p>";
    return;
  }
  const max = Math.max(...rows.map((row) => row[1]), 1);
  $("scoreChart").innerHTML = `<div class="hbar-list">${rows.map(([score, count]) => `
    <div class="hbar-row">
      <strong>${score}</strong>
      <div class="hbar-track"><span class="hbar-fill" style="width:${(count / max) * 100}%"></span></div>
      <em>${count} 场</em>
    </div>
  `).join("")}</div>`;
}

function renderXgChart(matches) {
  const buckets = [
    { label: "≤2.0", count: 0 },
    { label: "2.0-2.5", count: 0 },
    { label: "2.5-3.0", count: 0 },
    { label: "3.0+", count: 0 },
  ];
  matches.forEach((match) => {
    const value = totalXg(match);
    if (value <= 2) buckets[0].count += 1;
    else if (value <= 2.5) buckets[1].count += 1;
    else if (value <= 3) buckets[2].count += 1;
    else buckets[3].count += 1;
  });
  const max = Math.max(...buckets.map((bucket) => bucket.count), 1);
  $("xgChart").innerHTML = `<div class="hbar-list">${buckets.map((bucket) => `
    <div class="hbar-row">
      <strong>${bucket.label}</strong>
      <div class="hbar-track"><span class="hbar-fill" style="width:${(bucket.count / max) * 100}%"></span></div>
      <em>${bucket.count} 场</em>
    </div>
  `).join("")}</div>`;
}

function groupPowerRows(matches) {
  const groups = [...new Set(matches.map((match) => match.group))].sort();
  return groups.map((group) => {
    const rows = matches.filter((match) => match.group === group);
    const teams = [...new Set(rows.flatMap((match) => [match.home, match.away]))];
    const teamPower = teams.map((team) => {
      const related = rows.filter((match) => match.home === team || match.away === team);
      const avgWin = related.reduce((sum, match) => {
        if (match.home === team) return sum + Number(match.home_win_pct);
        return sum + Number(match.away_win_pct);
      }, 0) / related.length;
      return { team, avgWin };
    }).sort((a, b) => b.avgWin - a.avgWin);
    const spread = teamPower[0].avgWin - teamPower[teamPower.length - 1].avgWin;
    const competitiveness = Math.max(0, 100 - spread * 1.55);
    return { group, leader: teamPower[0].team, competitiveness, teamPower };
  });
}

function renderCompetitionChart(matches) {
  const rows = groupPowerRows(matches).sort((a, b) => b.competitiveness - a.competitiveness).slice(0, 7);
  if (!rows.length) {
    $("competitionChart").innerHTML = "<p class='muted empty-state'>暂无小组数据</p>";
    return;
  }
  const max = Math.max(...rows.map((row) => row.competitiveness), 1);
  $("competitionChart").innerHTML = `<div class="hbar-list">${rows.map((row) => `
    <div class="hbar-row">
      <strong>${row.group} 组</strong>
      <div class="hbar-track"><span class="hbar-fill" style="width:${(row.competitiveness / max) * 100}%"></span></div>
      <em>${row.competitiveness.toFixed(0)}</em>
    </div>
  `).join("")}</div>`;
}

function renderErrors() {
  const errors = [...(snapshot.source_errors || [])];
  if (snapshot.last_sync_error) errors.push(snapshot.last_sync_error);
  $("errorBox").classList.toggle("hidden", errors.length === 0);
  $("errorBox").textContent = errors.length ? `实时源提示：${errors.join("；")}` : "";
}

function render() {
  if (!snapshot) return;
  fillGroups();
  const matches = filteredMatches();
  renderKpis();
  renderGroupBoard(matches);
  renderFeatured(matches);
  renderTimeline(matches);
  renderRankings(matches);
  renderAnalytics(matches);
  renderTable(matches);
  renderErrors();
}

async function loadSnapshot(force = false) {
  $("refresh").disabled = true;
  $("refreshCountdown").textContent = force ? "正在同步" : "正在刷新";
  try {
    const endpoint = force ? "/api/refresh" : "/api/snapshot";
    const response = await fetch(`${endpoint}?ts=${Date.now()}`);
    snapshot = await response.json();
    if (snapshot.error) throw new Error(snapshot.error);
    render();
    scheduleAutoRefresh();
  } catch (error) {
    $("errorBox").classList.remove("hidden");
    $("errorBox").textContent = `加载失败：${error.message}`;
    scheduleAutoRefresh();
  } finally {
    $("refresh").disabled = false;
  }
}

["search", "groupFilter", "modeFilter"].forEach((id) => {
  $(id).addEventListener("input", render);
});

$("refresh").addEventListener("click", () => loadSnapshot(true));
loadSnapshot();
