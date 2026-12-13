"use strict";
/* ATLAS SPA — vanilla JS, no build step. Talks only to the real ATLAS API. */
const $ = (s, el=document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const keyInput = $("#apikey");
keyInput.value = sessionStorage.getItem("atlas_key") || "";
keyInput.addEventListener("change", () => {
  sessionStorage.setItem("atlas_key", keyInput.value.trim()); refresh();
});
const apiKey = () => keyInput.value.trim();

async function api(path, options = {}) {
  const res = await fetch(path, {
    method: options.method || "GET",
    headers: {"Content-Type": "application/json", "X-API-Key": apiKey()},
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}
const err = e => `<p class="error">${esc(e.message)}</p>`;

const titles = {dashboard:"Dashboard",agents:"Centro de agentes",memory:"Explorador de memoria",
  graph:"Grafo de conocimiento",research:"Centro de investigación",tasks:"Proyectos y tareas",
  terminal:"Terminal controlada",files:"Explorador de archivos",metrics:"Panel de métricas",
  history:"Historial de operaciones",evaluation:"Evaluación y optimización continua",config:"Configuración de proveedores de IA"};
let current = "dashboard";
$("#nav").addEventListener("click", e => {
  const btn = e.target.closest("button[data-view]"); if (!btn) return;
  current = btn.dataset.view;
  document.querySelectorAll("#nav button").forEach(b =>
    b.classList.toggle("active", b === btn));
  document.querySelectorAll(".view").forEach(v => v.classList.add("hidden"));
  $("#view-" + current).classList.remove("hidden");
  $("#view-title").textContent = titles[current];
  refresh();
});

async function refresh() {
  try {
    const h = await api("/api/health");
    $("#health").textContent = `● ${h.status} · modo ${h.mode} · v${h.version}`;
  } catch (e) { $("#health").textContent = "● sin conexión / clave inválida"; }
  ({dashboard, agents, memory, graph, research, tasks, terminal, files,
    metrics, history, evaluation, config}[current] || dashboard)();
}

async function dashboard() {
  const el = $("#view-dashboard");
  try {
    const [m, t, ev] = await Promise.all(
      [api("/api/metrics"), api("/api/tasks"), api("/api/events?limit=12")]);
    const c = m.counts;
    el.innerHTML = `<div class="grid">
      ${[["Memorias",c.memories],["Nodos del grafo",c.nodes],["Aristas",c.edges],
         ["Tareas",c.tasks],["Informes de investigación",c.research_reports],
         ["Eventos",c.events]].map(([l,n]) =>
        `<div class="card"><div class="num">${n}</div><div class="lbl">${l}</div></div>`).join("")}
      </div>
      <h2>Tareas recientes</h2>${taskTable(t.tasks.slice(0,8))}
      <h2>Eventos recientes (SSE en vivo en Historial)</h2>
      <pre>${esc(ev.events.map(e => `${new Date(e.created_at*1000).toLocaleTimeString()}  ${e.kind}  ${JSON.stringify(e.payload)}`).join("\n") || "Sin eventos")}</pre>`;
  } catch (e) { el.innerHTML = err(e); }
}
const taskTable = tasks => tasks.length ? `<table><tr><th>#</th><th>Título</th><th>Tipo</th><th>Estado</th></tr>
  ${tasks.map(t => `<tr><td>${t.id}</td><td>${esc(t.title)}</td><td><span class="tag">${esc(t.kind)}</span></td>
  <td>${esc(t.status)}</td></tr>`).join("")}</table>` : `<p class="muted">Sin tareas todavía.</p>`;

async function agents() {
  const el = $("#view-agents");
  try {
    const {agents} = await api("/api/agents");
    el.innerHTML = `<p class="muted">Cada agente ejecuta cómputo real y declara su método.
      Sin credenciales LLM del operador, el modo es determinista: ATLAS no simula inteligencia.</p>
      <div class="grid">${agents.map(a => `<div class="card"><h3>${esc(a.name)}</h3>
      <p>${esc(a.role)}</p><p class="muted">Método: ${esc(a.method)}</p>
      <span class="tag">${esc(a.mode)}</span></div>`).join("")}</div>`;
  } catch (e) { el.innerHTML = err(e); }
}

async function memory() {
  const el = $("#view-memory");
  el.innerHTML = `<form id="mem-search"><div class="row">
      <input name="q" placeholder="Buscar en memoria (FTS5 + TF-IDF híbrido)" style="flex:1">
      <button class="action">Buscar</button></div></form>
    <div id="mem-results"></div>
    <h2>Añadir conocimiento</h2>
    <form id="mem-add">
      <input name="title" placeholder="Título" required>
      <textarea name="body" placeholder="Contenido" rows="3" required></textarea>
      <div class="row"><select name="kind" style="flex:1">
        <option value="fact">Hecho</option><option value="hypothesis">Hipótesis</option>
        <option value="conclusion">Conclusión</option><option value="experience">Experiencia</option>
      </select><input name="subject" placeholder="Tema (para contradicciones)" style="flex:1">
      <input name="source" placeholder="Procedencia / fuente" style="flex:1"></div>
      <button class="action">Guardar en memoria</button></form>
    <h2>Contradicciones detectadas</h2><div id="mem-contra">…</div>
    <h2>Memorias recientes</h2><div id="mem-list">…</div>`;
  const list = async () => {
    const [{memories}, {contradictions}] = await Promise.all(
      [api("/api/memory?limit=30"), api("/api/memory/contradictions")]);
    $("#mem-list").innerHTML = memories.map(m =>
      `<div class="card"><span class="tag">${esc(m.kind)}</span> <strong>#${m.id} ${esc(m.title)}</strong>
       <p>${esc(m.body)}</p><small class="muted">Fuente: ${esc(m.source || "—")} ·
       confianza ${m.confidence} · tema ${esc(m.subject || "—")}</small></div>`).join("")
       || `<p class="muted">Memoria vacía.</p>`;
    $("#mem-contra").innerHTML = contradictions.length ? contradictions.map(c =>
      `<div class="card"><strong>${esc(c.subject)}</strong> — ${esc(c.reason)}<br>
       #${c.a.id}: ${esc(c.a.body)}<br>#${c.b.id}: ${esc(c.b.body)}</div>`).join("")
      : `<p class="ok">Ninguna contradicción detectada por la heurística.</p>`;
  };
  list().catch(e => { el.innerHTML = err(e); });
  $("#mem-search").addEventListener("submit", async e => {
    e.preventDefault();
    const q = new FormData(e.target).get("q");
    try {
      const {results} = await api("/api/memory/search?q=" + encodeURIComponent(q));
      $("#mem-results").innerHTML = results.map(r =>
        `<div class="card"><strong>#${r.id} ${esc(r.title)}</strong>
         <span class="tag">score ${r.score}</span><p>${esc(r.body)}</p>
         <small class="muted">FTS ${r.fts_score} · TF-IDF ${r.tfidf_score} · fuente ${esc(r.source)}</small></div>`
      ).join("") || `<p class="muted">Sin resultados.</p>`;
    } catch (e2) { $("#mem-results").innerHTML = err(e2); }
  });
  $("#mem-add").addEventListener("submit", async e => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    try { await api("/api/memory", {method:"POST", body:f}); e.target.reset(); list(); }
    catch (e2) { alert(e2.message); }
  });
}

async function graph() {
  const el = $("#view-graph");
  try {
    const g = await api("/api/graph");
    const W = 1000, H = 520, cx = W/2, cy = H/2, R = Math.min(W,H)/2 - 70;
    const pos = {};
    g.nodes.forEach((n,i) => {
      const a = (2*Math.PI*i)/Math.max(1,g.nodes.length);
      pos[n.id] = [cx + R*Math.cos(a), cy + R*Math.sin(a)];
    });
    el.innerHTML = `<p class="muted">${g.nodes.length} nodos · ${g.edges.length} aristas.
      Haz clic en un nodo para ver sus vecinos.</p>
      <svg id="graph-svg" viewBox="0 0 ${W} ${H}">
      ${g.edges.map(e => `<line x1="${pos[e.src][0]}" y1="${pos[e.src][1]}"
        x2="${pos[e.dst][0]}" y2="${pos[e.dst][1]}"><title>${esc(e.relation)}</title></line>`).join("")}
      ${g.nodes.map(n => `<g class="node" data-label="${esc(n.label)}">
        <circle cx="${pos[n.id][0]}" cy="${pos[n.id][1]}" r="26"></circle>
        <text x="${pos[n.id][0]}" y="${pos[n.id][1]+42}" text-anchor="middle">${esc(n.label)}</text></g>`).join("")}
      </svg><div id="graph-detail"></div>
      <h2>Añadir relación</h2><form id="edge-add"><div class="row">
        <input name="src" placeholder="Desde" required style="flex:1">
        <input name="relation" placeholder="Relación" required style="flex:1">
        <input name="dst" placeholder="Hasta" required style="flex:1">
        <button class="action">Añadir</button></div></form>`;
    el.querySelectorAll(".node").forEach(node =>
      node.addEventListener("click", async () => {
        const d = await api("/api/graph/neighbors?label=" +
          encodeURIComponent(node.dataset.label));
        $("#graph-detail").innerHTML = `<div class="card"><strong>${esc(d.node.label)}</strong>
          <p>Salientes: ${d.outgoing.map(o => `${esc(o.relation)} → ${esc(o.node.label)}`).join(", ") || "—"}</p>
          <p>Entrantes: ${d.incoming.map(o => `${esc(o.node.label)} → ${esc(o.relation)}`).join(", ") || "—"}</p></div>`;
      }));
    $("#edge-add").addEventListener("submit", async e => {
      e.preventDefault();
      await api("/api/graph/edges", {method:"POST",
        body:Object.fromEntries(new FormData(e.target))});
      graph();
    });
  } catch (e) { el.innerHTML = err(e); }
}

async function research() {
  const el = $("#view-research");
  el.innerHTML = `<form id="res-form">
      <textarea name="question" rows="3" placeholder="Pregunta compleja de investigación" required></textarea>
      <input name="urls" placeholder="URLs autorizadas separadas por comas (opcional)">
      <button class="action">Investigar</button></form><div id="res-out"></div>
    <h2>Informes anteriores</h2><div id="res-list">…</div>`;
  api("/api/research").then(({reports}) => {
    $("#res-list").innerHTML = reports.map(r =>
      `<div class="card">#${r.id} ${esc(r.question)} —
       <span class="tag">${r.sufficient ? "evidencia suficiente" : "evidencia insuficiente"}</span></div>`
    ).join("") || `<p class="muted">Sin informes.</p>`;
  }).catch(e => { $("#res-list").innerHTML = err(e); });
  $("#res-form").addEventListener("submit", async e => {
    e.preventDefault();
    const f = new FormData(e.target);
    $("#res-out").innerHTML = `<p class="muted">Investigando…</p>`;
    try {
      const r = await api("/api/research", {method:"POST", body:{
        question: f.get("question"),
        urls: String(f.get("urls")||"").split(",").map(s=>s.trim()).filter(Boolean)}});
      $("#res-out").innerHTML = `<pre>${esc(r.report)}</pre>`;
    } catch (e2) { $("#res-out").innerHTML = err(e2); }
  });
}

async function tasks() {
  const el = $("#view-tasks");
  el.innerHTML = `<form id="task-form">
      <input name="title" placeholder="Título de la tarea">
      <textarea name="goal" rows="3" placeholder="Objetivo complejo" required></textarea>
      <div class="row"><select name="kind" style="flex:1">
        <option value="general">General</option><option value="research">Investigación</option>
        <option value="code">Código</option><option value="audit">Auditoría</option></select>
      <input name="target" placeholder="Ruta a analizar (relativa al proyecto, opcional)" style="flex:2">
      <button class="action">Crear y ejecutar</button></div></form>
    <div id="task-out"></div><h2>Tareas</h2><div id="task-list">…</div>`;
  const list = async () => {
    const {tasks} = await api("/api/tasks");
    $("#task-list").innerHTML = taskTable(tasks) +
      tasks.slice(0,10).map(t =>
        `<button class="ghost" data-task="${t.id}">Ver #${t.id}</button>`).join(" ");
    el.querySelectorAll("[data-task]").forEach(b =>
      b.addEventListener("click", async () => {
        const t = await api("/api/tasks/" + b.dataset.task);
        $("#task-out").innerHTML = `<pre>${esc(t.result || "(sin resultado)")}</pre>` +
          t.steps.map(s => `<div class="card"><strong>${esc(s.agent)}</strong>
            <span class="tag">${esc(s.status)}</span> intentos ${s.attempts}
            <pre>${esc(s.result)}</pre></div>`).join("");
      }));
  };
  list().catch(e => { $("#task-list").innerHTML = err(e); });
  $("#task-form").addEventListener("submit", async e => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    if (!f.target) delete f.target;
    $("#task-out").innerHTML = `<p class="muted">Ejecutando agentes…</p>`;
    try {
      const t = await api("/api/tasks", {method:"POST", body:{...f, run:true}});
      $("#task-out").innerHTML =
        `<p>Tarea #${t.id}: <strong>${esc(t.status)}</strong> · memoria ${t.memory_id ?? "—"}</p>
         <pre>${esc(t.result)}</pre>`;
      list();
    } catch (e2) { $("#task-out").innerHTML = err(e2); }
  });
}

function terminal() {
  const el = $("#view-terminal");
  el.innerHTML = `<p class="muted">Vocabulario fijo y auditado: help, ls, cat, analyze,
    memory, metrics, agents, tasks. No hay shell arbitraria, por diseño.</p>
    <pre id="term-out">ATLAS terminal controlada. Escribe 'help'.</pre>
    <form id="term-form"><div class="row"><input name="command" placeholder="help"
      autocomplete="off" style="flex:1"><button class="action">Ejecutar</button></div></form>`;
  $("#term-form").addEventListener("submit", async e => {
    e.preventDefault();
    const command = new FormData(e.target).get("command");
    try {
      const r = await api("/api/terminal", {method:"POST", body:{command}});
      $("#term-out").textContent += `\n$ ${command}\n${r.output}`;
    } catch (e2) { $("#term-out").textContent += `\n$ ${command}\nERROR: ${e2.message}`; }
    e.target.reset();
  });
}

async function files() {
  const el = $("#view-files");
  const show = async (path) => {
    try {
      const d = await api("/api/files?path=" + encodeURIComponent(path));
      el.innerHTML = `<h2>workspace/${esc(d.path)}</h2>` + (d.entries.map(en =>
        `<div class="row"><span>${en.dir ? "📁" : "📄"} ${esc(en.name)}</span>
         ${en.dir ? `<button class="ghost" data-dir="${esc((path==="."?"":path+"/")+en.name)}">Abrir</button>`
                  : `<button class="ghost" data-file="${esc((path==="."?"":path+"/")+en.name)}">Leer</button>
                     <span class="muted">${en.size} bytes</span>`}</div>`).join("")
        || `<p class="muted">Directorio vacío.</p>`) + `<div id="file-out"></div>`;
      el.querySelectorAll("[data-dir]").forEach(b =>
        b.addEventListener("click", () => show(b.dataset.dir)));
      el.querySelectorAll("[data-file]").forEach(b =>
        b.addEventListener("click", async () => {
          const f = await api("/api/files/read?path=" + encodeURIComponent(b.dataset.file));
          $("#file-out").innerHTML = `<pre>${esc(f.content)}</pre>` +
            (f.injection_patterns.length
              ? `<p class="error">Patrones de prompt injection detectados: ${f.injection_patterns.length}</p>` : "");
        }));
    } catch (e) { el.innerHTML = err(e); }
  };
  show(".");
}

async function metrics() {
  const el = $("#view-metrics");
  try {
    const m = await api("/api/metrics");
    el.innerHTML = `<div class="grid">
      <div class="card"><div class="num">${m.uptime_seconds}s</div><div class="lbl">Uptime</div></div>
      <div class="card"><div class="num">${m.total_step_attempts}</div><div class="lbl">Intentos de pasos</div></div>
      ${Object.entries(m.counts).map(([k,v]) =>
        `<div class="card"><div class="num">${v}</div><div class="lbl">${esc(k)}</div></div>`).join("")}
      </div><h2>Detalle</h2><pre>${esc(JSON.stringify(m, null, 2))}</pre>`;
  } catch (e) { el.innerHTML = err(e); }
}

let eventSource = null;
async function history() {
  const el = $("#view-history");
  try {
    const [{events}, {audit}] = await Promise.all(
      [api("/api/events?limit=50"), api("/api/audit")]);
    el.innerHTML = `<h2>Eventos (SSE en vivo)</h2><pre id="live-events">${
      esc(events.map(e => `${e.id}  ${e.kind}  ${JSON.stringify(e.payload)}`).join("\n"))}</pre>
      <h2>Auditoría</h2><table><tr><th>Actor</th><th>Acción</th><th>Detalle</th><th>Hora</th></tr>
      ${audit.map(a => `<tr><td>${esc(a.actor)}</td><td>${esc(a.action)}</td>
        <td>${esc(a.detail)}</td><td>${new Date(a.created_at*1000).toLocaleString()}</td></tr>`).join("")}
      </table>`;
    if (eventSource) eventSource.close();
    const {token} = await api("/api/events/token", {method: "POST", body: {}});
    eventSource = new EventSource("/api/events/stream?token=" + encodeURIComponent(token));
    eventSource.onmessage = ev => {
      const pre = $("#live-events");
      if (pre) pre.textContent += "\n" + ev.data;
    };
  } catch (e) { el.innerHTML = err(e); }
}

async function evaluation() {
  const el = $("#view-evaluation");
  try {
    const [agents, failures, history] = await Promise.all([
      api("/api/evaluation/agents"), api("/api/evaluation/failures"),
      api("/api/evaluation/history")]);
    el.innerHTML = `<p class="muted">Métricas reales del historial. Los experimentos
      corren aislados; una optimización solo se aplica si mejora sin regresión en
      métricas protegidas, si no se revierte automáticamente. Parámetros de
      seguridad protegidos: ${history.protected_parameters.map(p =>
        `<span class="tag">${esc(p)}</span>`).join(" ")}</p>
      <div class="row"><button class="action" id="ev-compare">Comparar estrategias</button>
      <button class="ghost" id="ev-worse">Probar optimización peor (debe revertirse)</button></div>
      <div id="ev-out"></div>
      <h2>Configuración activa</h2><pre>${esc(JSON.stringify(history.current, null, 2))}</pre>
      <h2>Rendimiento por agente y tipo de tarea</h2>
      ${agents.agents.length ? `<table><tr><th>Agente</th><th>Tipo</th><th>Ejecuciones</th>
        <th>Éxito</th><th>Duración media</th><th>Reintentos</th><th>Causas</th></tr>
        ${agents.agents.map(a => `<tr><td>${esc(a.agent)}</td><td>${esc(a.task_kind)}</td>
        <td>${a.executions}</td><td>${a.success_rate}</td><td>${a.mean_duration_ms} ms</td>
        <td>${a.total_retries}</td><td>${esc(JSON.stringify(a.failures_by_root_cause))}</td></tr>`).join("")}
        </table>` : `<p class="muted">Aún no hay ejecuciones registradas.</p>`}
      <h2>Análisis de fallos</h2><pre>${esc(JSON.stringify(failures, null, 2))}</pre>
      <h2>Versiones, experimentos y registro</h2>
      <pre>${esc(JSON.stringify({versions: history.config_versions,
        experiments: history.experiments.slice(0, 10),
        log: history.optimization_log.slice(0, 10)}, null, 2))}</pre>`;
    $("#ev-compare").addEventListener("click", async () => {
      $("#ev-out").innerHTML = `<p class="muted">Ejecutando ambas estrategias en aislamiento…</p>`;
      try {
        const r = await api("/api/evaluation/compare-strategies",
          {method: "POST", body: {seed: 42}});
        $("#ev-out").innerHTML = `<pre>${esc(JSON.stringify(r, null, 2))}</pre>`;
      } catch (e) { $("#ev-out").innerHTML = err(e); }
    });
    $("#ev-worse").addEventListener("click", async () => {
      $("#ev-out").innerHTML = `<p class="muted">Evaluando configuración peor en aislamiento…</p>`;
      try {
        const r = await api("/api/evaluation/optimize", {method: "POST",
          body: {config: {retrieval_limit: 1}, seed: 42}});
        $("#ev-out").innerHTML = `<p>Resultado: <strong>${esc(r.outcome)}</strong>
          (versión activa ${r.active_version})</p>
          <pre>${esc(JSON.stringify(r.verdict, null, 2))}</pre>`;
      } catch (e) { $("#ev-out").innerHTML = err(e); }
    });
  } catch (e) { el.innerHTML = err(e); }
}

async function config() {
  const el = $("#view-config");
  try {
    const c = await api("/api/config");
    el.innerHTML = `<div class="card"><h3>Proveedor de IA</h3>
      <p>Modo: <span class="tag">${esc(c.llm.mode)}</span>
      Proveedor: ${esc(c.llm.provider || "—")} · Modelo: ${esc(c.llm.model || "—")}</p>
      <p class="muted">${esc(c.llm.note)}</p>
      <p class="muted">Para activar un modelo real, el operador define en el entorno:
      ATLAS_LLM_PROVIDER, ATLAS_LLM_BASE_URL, ATLAS_LLM_API_KEY, ATLAS_LLM_MODEL.
      La clave nunca se guarda ni se devuelve por la API.</p></div>
      <div class="card"><h3>Seguridad</h3>
      <p>Claves API configuradas: <strong>${c.keys_configured ? "sí" : "no (clave aleatoria de un solo uso al arrancar)"}</strong></p>
      <p>Workspace (jail de herramientas): <code>${esc(c.workspace)}</code></p></div>
      <div class="card"><h3>Herramientas permitidas</h3>
      ${c.tools.map(t => `<span class="tag">${esc(t.name)}${t.destructive ? " · destructiva, requiere aprobación admin" : ""}</span>`).join(" ")}
      </div>`;
  } catch (e) { el.innerHTML = err(e); }
}

refresh();
