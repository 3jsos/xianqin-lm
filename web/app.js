const state = {
  dir: "to_zhouli",
  mode: "forest",
  level: "middle",
  plainMode: "direct",
  meta: null,
  last: null,
  busy: false,
};

const STORE_KEY = "zhouli_last_v1";

const EXAMPLES = {
  to_zhouli: [
    "疯狂星期四，谁愿请我一食才合乎周礼",
    "朋友借钱不还，我该怎么温言相劝",
    "室友半夜打游戏开麦，我快疯了",
    "老板又让周末加班，我想拒绝",
    "我想请大家点个赞，但不好意思直说",
  ],
  to_plain: [
    "吾聞古人設宴，非徒為口腹也，亦以觀朋友之義。今逢星期四，吾求一食於諸君，似為口饞，實以仁義相期。",
    "同居一室，貴在各守其時。今夜半猶有呼喝，吾不欲直斥其喧，惟曰此時辰亂矣。",
  ],
};

const $ = (id) => document.getElementById(id);
const input = $("input");
const count = $("count");
const limitEl = $("limit");
const go = $("go");
const badge = $("modelBadge");
const resultPanel = $("resultPanel");
const errorPanel = $("errorPanel");
const output = $("output");

function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

async function boot() {
  try {
    const r = await fetch("/api/meta");
    state.meta = await r.json();
  } catch (e) {
    state.meta = null;
  }
  renderControls();
  renderExamples();
  syncDirection();
  pollHealth();
}

async function pollHealth() {
  try {
    const r = await fetch("/api/health");
    const j = await r.json();
    if (j.status === "ok") {
      badge.textContent = "本地模型 · 已就绪";
      badge.className = "badge ok";
      return;
    }
    badge.textContent = "本地模型 · 加载中";
    badge.className = "badge";
  } catch (e) {
    badge.textContent = "服务未连接";
    badge.className = "badge bad";
  }
  setTimeout(pollHealth, 2500);
}

function modeList() {
  return state.dir === "to_zhouli"
    ? (state.meta?.modes || [
        { key: "wind", text: "疾如风" }, { key: "forest", text: "徐如林" },
        { key: "fire", text: "侵掠如火" }, { key: "mountain", text: "不动如山" },
        { key: "veil", text: "难知如阴" }, { key: "thunder", text: "动如雷震" }])
    : (state.meta?.plainModes || [
        { key: "direct", text: "直白释义" }, { key: "explain", text: "耐心讲明" },
        { key: "subtext", text: "潜台词版" }, { key: "roast", text: "锐评拆穿" }]);
}

function setHint(text, strong) {
  const el = $("modeHint");
  if (!el) return;
  el.textContent = text || "";
  el.classList.toggle("strong", !!strong);
}

function currentHint() {
  const list = modeList();
  const key = state.dir === "to_zhouli" ? state.mode : state.plainMode;
  const m = list.find((x) => x.key === key);
  return m ? (m.hint || m.text) : "";
}

function renderControls() {
  const modes = $("modes");
  modes.innerHTML = "";
  const plain = state.dir !== "to_zhouli";
  const mc = $("modeControl");
  const lv = $("levelControl");
  if (mc) mc.style.display = plain ? "none" : "";
  if (lv) lv.style.display = plain ? "none" : "";
  if (plain) { $("modeHint").textContent = ""; return; }
  modeList().forEach((m) => {
    const b = document.createElement("button");
    b.className = "pill" + ((state.dir === "to_zhouli" ? state.mode : state.plainMode) === m.key ? " active" : "");
    b.textContent = m.text;
    b.onclick = () => {
      if (state.dir === "to_zhouli") state.mode = m.key; else state.plainMode = m.key;
      renderControls();
      setHint(m.hint || m.text, true);
    };
    b.onmouseenter = () => setHint(m.hint || m.text, true);
    b.onmouseleave = () => setHint(currentHint(), false);
    modes.appendChild(b);
  });

  const levels = $("levels");
  if (levels) {
    levels.innerHTML = "";
    const list = state.meta?.levels || [
      { key: "brief", text: "片言 100" },
      { key: "middle", text: "善哉问 400" },
      { key: "long", text: "大哉问 800" }];
    list.forEach((l) => {
      const b = document.createElement("button");
      b.className = "pill" + (state.level === l.key ? " active" : "");
      b.textContent = l.text;
      b.onclick = () => { state.level = l.key; renderControls(); };
      levels.appendChild(b);
    });
    const lc = $("levelControl");
    if (lc) lc.style.display = state.dir === "to_zhouli" ? "" : "none";
  }
  setHint(currentHint(), false);
}

function renderExamples() {
  const box = $("examples");
  box.innerHTML = "";
  (EXAMPLES[state.dir] || []).forEach((t) => {
    const b = document.createElement("button");
    b.className = "chip";
    b.textContent = t.length > 26 ? t.slice(0, 26) + "…" : t;
    b.title = t;
    b.onclick = () => { input.value = t; onInput(); input.focus(); };
    box.appendChild(b);
  });
}

function syncDirection() {
  const ask = state.dir === "to_zhouli";
  $("inputLabel").textContent = ask ? "原话" : "周礼体原文";
  $("modeLabel").textContent = ask ? "辞气" : "释法";
  $("resultLabel").textContent = ask ? "礼帖" : "释帖";
  go.textContent = ask ? "问 礼" : "释 礼";
  limitEl.textContent = ask ? (state.meta?.maxAsk || 300) : (state.meta?.maxPlain || 900);
  input.placeholder = ask
    ? "例：老板又让周末加班，我想拒绝"
    : "例：吾聞古人設宴，非徒為口腹也，亦以觀朋友之義……";
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.dir === state.dir));
  renderExamples();
  renderControls();
  onInput();
}

function onInput() {
  count.textContent = input.value.length;
  const ask = state.dir === "to_zhouli";
  const limit = ask ? (state.meta?.maxAsk || 300) : (state.meta?.maxPlain || 900);
  input.maxLength = limit;
  count.style.color = input.value.length > limit ? "#8b1e1e" : "";
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.onclick = () => {
    state.dir = tab.dataset.dir;
    resultPanel.hidden = true;
    errorPanel.hidden = true;
    syncDirection();
  };
});

input.addEventListener("input", onInput);
input.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); submit(); }
});

async function submit() {
  if (state.busy) return;
  const text = input.value.trim();
  if (!text) {
    showError("先写一句话，再来问礼。");
    return;
  }
  const ask = state.dir === "to_zhouli";
  state.busy = true;
  go.disabled = true;
  go.textContent = ask ? "问礼中" : "释礼中";
  go.classList.add("loading-dots");
  errorPanel.hidden = true;
  resultPanel.hidden = true;

  try {
    let r, j;
    for (let attempt = 0; attempt < 40; attempt++) {
      r = await fetch("/api/translate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text,
          direction: state.dir,
          mode: state.mode,
          level: state.level,
          plainMode: state.plainMode,
        }),
      });
      j = await r.json();
      if (r.ok) break;
      if (r.status === 503 && /正忙|加载/.test(j.error || "")) {
        $("latency").textContent = "上一篇还在生成，排队中……";
        await new Promise((res) => setTimeout(res, 3000));
        continue;
      }
      throw new Error(j.error || "生成失败");
    }
    if (!r.ok) throw new Error(j.error || "模型一直忙，请稍后再试");
    state.last = j;
    try { localStorage.setItem(STORE_KEY, JSON.stringify({ ...j, input: text, dir: state.dir, ts: Date.now() })); } catch (e) {}
    output.textContent = j.result;
    const tier = { brief: "片言", middle: "善哉问", long: "大哉问" }[j.level] || "";
    $("latency").textContent = `本地生成 ${(j.ms / 1000).toFixed(1)}s · ${j.chars} 字${tier ? " · " + tier : ""}`;
    if (j.quote && !String(j.result || "").includes("《" + (j.quote.book || "周礼"))) {
      const ql = $("quoteLine");
      ql.innerHTML = `<b>《${j.quote.book || "周礼"}·${j.quote.chapter}》</b>曰：“${j.quote.text}”`;
      ql.hidden = false;
    } else {
      $("quoteLine").hidden = true;
    }
    resultPanel.hidden = false;
    resultPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (e) {
    showError(e.message || "生成失败，请稍后再试");
  } finally {
    state.busy = false;
    go.disabled = false;
    go.classList.remove("loading-dots");
    go.textContent = ask ? "问 礼" : "释 礼";
  }
}

function showError(msg) {
  $("errorText").textContent = msg;
  errorPanel.hidden = false;
}

go.onclick = submit;

$("copyBtn").onclick = async () => {
  if (!state.last) return;
  try {
    await navigator.clipboard.writeText(state.last.result);
    $("copyBtn").textContent = "已复制";
    setTimeout(() => ($("copyBtn").textContent = "复制"), 1400);
  } catch (e) {
    showError("复制失败，请手动选中文字。");
  }
};

$("againBtn").onclick = () => submit();

$("cardBtn").onclick = () => {
  if (!state.last) return;
  downloadCard(state.last);
};

function wrap(ctx, text, maxWidth) {
  const lines = [];
  for (const para of text.split("\n")) {
    let line = "";
    for (const ch of para) {
      if (ctx.measureText(line + ch).width > maxWidth && line) {
        lines.push(line);
        line = ch;
      } else {
        line += ch;
      }
    }
    lines.push(line);
  }
  return lines;
}

function downloadCard(data) {
  const W = 900;
  const scale = 2;
  const pad = 70;
  const cv = document.createElement("canvas");
  cv.width = W * scale;
  cv.height = 1200 * scale;
  const ctx = cv.getContext("2d");
  ctx.scale(scale, scale);

  // paper
  const bg = ctx.createLinearGradient(0, 0, 0, 1200);
  bg.addColorStop(0, "#fdfaf1");
  bg.addColorStop(1, "#f2e9d6");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, 1200);

  // double frame
  ctx.strokeStyle = "rgba(139,30,30,.75)";
  ctx.lineWidth = 2;
  ctx.strokeRect(pad * 0.55, pad * 0.55, W - pad * 1.1, 1200 - pad * 1.1);
  ctx.strokeStyle = "rgba(139,30,30,.35)";
  ctx.lineWidth = 1;
  ctx.strokeRect(pad * 0.75, pad * 0.75, W - pad * 1.5, 1200 - pad * 1.5);

  // title
  ctx.fillStyle = "#8b1e1e";
  ctx.font = '600 34px "Noto Serif SC","Songti SC",STSong,SimSun,serif';
  ctx.textAlign = "left";
  ctx.fillText(data.direction === "to_zhouli" ? "礼 帖" : "释 帖", pad, 120);

  ctx.fillStyle = "rgba(70,55,40,.72)";
  ctx.font = '18px "Noto Serif SC","Songti SC",STSong,SimSun,serif';
  ctx.fillText(data.direction === "to_zhouli" ? "合乎周礼 · 先秦两汉" : "释礼 · 翻回人话", pad, 152);

  // body
  ctx.fillStyle = "#241d18";
  ctx.font = '27px "Noto Serif SC","Songti SC",STSong,SimSun,serif';
  const lines = wrap(ctx, data.result, W - pad * 2);
  let y = 222;
  for (const line of lines) {
    ctx.fillText(line, pad, y);
    y += 50;
  }

  // seal
  ctx.save();
  ctx.translate(W - 150, 1080);
  ctx.rotate(-0.08);
  ctx.strokeStyle = "rgba(139,30,30,.8)";
  ctx.lineWidth = 3;
  ctx.strokeRect(-42, -42, 84, 84);
  ctx.fillStyle = "rgba(139,30,30,.85)";
  ctx.font = '46px "Songti SC",STSong,SimSun,serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("礼", 0, 2);
  ctx.restore();

  // footer
  ctx.fillStyle = "rgba(90,75,58,.6)";
  ctx.font = '16px "Noto Serif SC","Songti SC",STSong,SimSun,serif';
  ctx.textAlign = "left";
  ctx.fillText("xianqin-2stage · 本地先秦两汉模型", pad, 1128);

  const url = cv.toDataURL("image/png");
  const a = document.createElement("a");
  a.href = url;
  a.download = (data.direction === "to_zhouli" ? "礼帖-" : "释帖-") + Date.now() + ".png";
  a.click();
}


function renderRestored(j, note) {
  if (!j || !j.result) return;
  state.last = j;
  if (j.input) { input.value = j.input; }
  output.textContent = j.result;
  $("latency").textContent = note || "上次的礼帖";
  if (j.quote && !String(j.result).includes("《" + (j.quote.book || "周礼"))) {
    $("quoteLine").innerHTML = `<b>《${j.quote.book || "周礼"}·${j.quote.chapter}》</b>曰：“${j.quote.text}”`;
    $("quoteLine").hidden = false;
  } else {
    $("quoteLine").hidden = true;
  }
  resultPanel.hidden = false;
  errorPanel.hidden = true;
}

async function restoreLast() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORE_KEY) || "null");
    if (saved && saved.result) {
      renderRestored(saved, `上次的礼帖 · ${new Date(saved.ts).toLocaleTimeString("zh-CN", { hour12: false })}`);
      return;
    }
  } catch (e) {}
  // 刷新时若上一篇仍在生成，等它完成并从服务端取回
  for (let i = 0; i < 20; i++) {
    try {
      const r = await fetch("/api/last");
      const j = await r.json();
      if (j && j.result) {
        renderRestored(j, "已取回刚才的礼帖");
        return;
      }
    } catch (e) {}
    await new Promise((res) => setTimeout(res, 3000));
  }
}

boot();
restoreLast();
