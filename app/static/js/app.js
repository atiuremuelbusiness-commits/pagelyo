/* Pagelyo front-end: navigation, uploader, options, page editor, job polling. No dependencies. */
(function () {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  // ---------- navigation
  const toggle = $("[data-nav-toggle]");
  if (toggle) toggle.addEventListener("click", () => {
    const open = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("nav-open", open);
  });
  const langSel = $("[data-lang-select]");
  if (langSel) langSel.addEventListener("change", () => { location.href = langSel.value; });
  $$("[data-confirm]").forEach((f) => f.addEventListener("submit", (e) => {
    if (!confirm(f.dataset.confirm)) e.preventDefault();
  }));
  $$("[data-copy-target]").forEach((b) => b.addEventListener("click", () => {
    navigator.clipboard.writeText($(b.dataset.copyTarget).value || $(b.dataset.copyTarget).textContent);
    b.textContent = b.dataset.copied || "OK";
  }));

  // ---------- tool page
  const root = $("#tool");
  if (!root) return;
  const cfg = JSON.parse($("#tool-config").textContent);
  const L = JSON.parse($("#i18n").textContent);
  const csrf = $('meta[name="csrf-token"]').content;
  const drop = $("[data-drop]", root), input = $("#file-input"), list = $("[data-files]", root);
  const opts = $("[data-opts]", root), actions = $("[data-actions]", root), startBtn = $("[data-start]", root);
  const progress = $("[data-progress]", root), bar = $("[data-bar]", root), plabel = $("[data-progress-label]", root);
  const errorBox = $("[data-error]", root), result = $("[data-result]", root);
  const editor = $("[data-editor]", root), pagesEl = $("[data-pages]", root);
  const multi = cfg.combine === "many" || cfg.batch;
  const orderable = cfg.combine === "many";
  let files = [];
  let pages = [];
  let busy = false;

  const fmt = (s, vars) => String(s).replace(/\{(\w+)\}/g, (m, k) => (vars && k in vars ? vars[k] : m));
  const size = (n) => n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB";
  const errText = (code, detail) => fmt((L.errors && L.errors[code]) || L.generic, { detail: detail || "" });

  function showError(code, detail) {
    errorBox.textContent = errText(code, detail);
    errorBox.hidden = false;
  }
  function clearError() { errorBox.hidden = true; errorBox.textContent = ""; }

  // drop zone
  drop.addEventListener("click", (e) => { if (e.target.tagName !== "LABEL" && e.target !== input) input.click(); });
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => addFiles(e.dataTransfer.files));
  input.addEventListener("change", () => { addFiles(input.files); input.value = ""; });
  opts.addEventListener("submit", (e) => e.preventDefault());

  function addFiles(fileList) {
    if (busy) return;
    clearError();
    let incoming = Array.from(fileList || []);
    if (!incoming.length) return;
    if (!multi) { files.forEach(f => f.xhr && f.xhr.abort()); files = []; incoming = incoming.slice(0, 1); }
    if (files.length + incoming.length > cfg.maxFiles) {
      showError(cfg.combine === "one" && !cfg.batch ? "batch_premium" : "too_many_files");
      incoming = incoming.slice(0, Math.max(0, cfg.maxFiles - files.length));
    }
    for (const file of incoming) {
      if (file.size > cfg.maxMb * 1048576) { showError("too_large"); continue; }
      const item = { name: file.name, size: file.size, status: "uploading", progress: 0, range: "" };
      files.push(item);
      upload(file, item);
    }
    render();
  }

  function upload(file, item) {
    const xhr = new XMLHttpRequest();
    item.xhr = xhr;
    const data = new FormData();
    data.append("file", file);
    xhr.open("POST", "/api/upload?tool=" + encodeURIComponent(cfg.id));
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) { item.progress = e.loaded / e.total; renderItem(item); } };
    xhr.onload = () => {
      let res = {};
      try { res = JSON.parse(xhr.responseText); } catch (e) { /* keep empty */ }
      if (xhr.status === 200 && res.id) {
        Object.assign(item, { id: res.id, kind: res.kind, pages: res.pages, status: "ready", progress: 1 });
        if (cfg.id === "organize") buildEditor(item);
      } else {
        item.status = "error";
        item.error = errText(res.error || "internal_error", res.detail);
      }
      delete item.xhr;
      render();
    };
    xhr.onerror = () => { item.status = "error"; item.error = L.generic; render(); };
    xhr.send(data);
  }

  function renderItem(item) {
    if (item.el) {
      const b = item.el.querySelector(".mini-bar span");
      if (b) b.style.width = Math.round(item.progress * 100) + "%";
    }
  }

  function render() {
    list.innerHTML = "";
    files.forEach((item, i) => {
      const li = document.createElement("li");
      li.className = "file " + item.status;
      item.el = li;
      const name = document.createElement("span");
      name.className = "fname";
      name.textContent = item.name;
      const meta = document.createElement("span");
      meta.className = "fmeta";
      meta.textContent = item.status === "error" ? item.error : size(item.size) + (item.pages ? " · " + item.pages + " p." : "");
      li.append(name, meta);
      if (item.status === "uploading") {
        const mb = document.createElement("span");
        mb.className = "mini-bar";
        mb.innerHTML = "<span></span>";
        li.append(mb);
      }
      if (cfg.id === "merge" && item.status === "ready") {
        const r = document.createElement("input");
        r.className = "range-input";
        r.placeholder = L.merge_ranges;
        r.value = item.range;
        r.setAttribute("aria-label", L.merge_ranges + " – " + item.name);
        r.addEventListener("input", () => { item.range = r.value; });
        li.append(r);
      }
      const tools = document.createElement("span");
      tools.className = "ftools";
      if (orderable && files.length > 1) {
        tools.append(btn("↑", L.move_up, () => move(i, -1), i === 0), btn("↓", L.move_down, () => move(i, 1), i === files.length - 1));
      }
      tools.append(btn("×", L.remove, () => remove(i)));
      li.append(tools);
      list.append(li);
      renderItem(item);
    });
    const has = files.length > 0;
    list.hidden = !has;
    opts.hidden = !has || !opts.children.length;
    actions.hidden = !has;
    drop.classList.toggle("compact", has);
    startBtn.disabled = busy || !files.length || files.some((f) => f.status === "uploading");
    if (cfg.id === "organize") editor.hidden = !files.some((f) => f.status === "ready");
  }

  function btn(text, label, onClick, disabled) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "icon-btn";
    b.textContent = text;
    b.setAttribute("aria-label", label);
    b.title = label;
    b.disabled = !!disabled;
    b.addEventListener("click", onClick);
    return b;
  }
  function move(i, d) { const [x] = files.splice(i, 1); files.splice(i + d, 0, x); render(); }
  function remove(i) {
    const [x] = files.splice(i, 1);
    if (x.xhr) x.xhr.abort();
    if (cfg.id === "organize") { pages = []; pagesEl.innerHTML = ""; }
    render();
  }

  // ---------- page editor (organize)
  function buildEditor(item) {
    pages = Array.from({ length: item.pages || 0 }, (_, k) => ({ n: k + 1, rotate: 0, deleted: false }));
    drawPages(item);
  }
  function drawPages(item) {
    item = item || files[0];
    pagesEl.innerHTML = "";
    pages.forEach((p, idx) => {
      const li = document.createElement("li");
      li.className = "pg" + (p.deleted ? " deleted" : "");
      li.draggable = true;
      li.tabIndex = 0;
      li.dataset.idx = idx;
      li.setAttribute("aria-label", L.page + " " + p.n);
      const img = document.createElement("img");
      img.src = "/api/files/" + item.id + "/thumb/" + p.n;
      img.alt = L.page + " " + p.n;
      img.loading = "lazy";
      img.style.transform = "rotate(" + p.rotate + "deg)" + (p.rotate % 180 ? " scale(.72)" : "");
      const cap = document.createElement("span");
      cap.className = "pg-n";
      cap.textContent = p.n;
      const bar = document.createElement("span");
      bar.className = "pg-tools";
      bar.append(
        btn("↺", L.rotate_left, () => { p.rotate = (p.rotate + 270) % 360; drawPages(); }),
        btn("↻", L.rotate_right, () => { p.rotate = (p.rotate + 90) % 360; drawPages(); }),
        btn(p.deleted ? "+" : "×", p.deleted ? L.restore_page : L.delete_page, () => { p.deleted = !p.deleted; drawPages(); })
      );
      li.append(img, cap, bar);
      li.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/plain", idx); li.classList.add("dragging"); });
      li.addEventListener("dragend", () => li.classList.remove("dragging"));
      li.addEventListener("dragover", (e) => e.preventDefault());
      li.addEventListener("drop", (e) => {
        e.preventDefault();
        const from = +e.dataTransfer.getData("text/plain");
        const [x] = pages.splice(from, 1);
        pages.splice(idx, 0, x);
        drawPages();
      });
      li.addEventListener("keydown", (e) => {   // keyboard reorder: Alt + arrows
        if (!e.altKey || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
        const to = idx + (e.key === "ArrowLeft" ? -1 : 1);
        if (to < 0 || to >= pages.length) return;
        const [x] = pages.splice(idx, 1);
        pages.splice(to, 0, x);
        drawPages();
        pagesEl.children[to].focus();
      });
      pagesEl.append(li);
    });
  }

  // ---------- options
  function collectOptions() {
    const o = {};
    const fd = new FormData(opts);
    for (const [k, v] of fd.entries()) {
      if (k === "lang") (o.lang = o.lang || []).push(v);
      else o[k] = v;
    }
    if (cfg.id === "merge") o.ranges = files.map((f) => f.range || "");
    if (cfg.id === "organize") o.pages = pages.filter((p) => !p.deleted).map((p) => ({ n: p.n, rotate: p.rotate }));
    if (!o.lang && cfg.options.includes("lang")) o.lang = [cfg.lang];
    return o;
  }

  // ---------- run
  startBtn.addEventListener("click", async () => {
    clearError();
    if (!opts.hidden && !opts.reportValidity()) return;
    const ready = files.filter((f) => f.status === "ready");
    if (!ready.length) return showError("no_files");
    busy = true;
    render();
    showProgress(0, L.processing);
    try {
      const res = await fetch("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ tool: cfg.id, files: ready.map((f) => f.id), options: collectOptions() }),
      });
      const data = await res.json();
      if (!res.ok) throw data;
      poll(data.id);
    } catch (err) {
      fail(err.error || "internal_error", err.detail);
    }
  });

  function showProgress(p, label) {
    progress.hidden = false;
    bar.style.width = Math.max(4, Math.round(p * 100)) + "%";
    plabel.textContent = label;
  }

  function fail(code, detail) {
    busy = false;
    progress.hidden = true;
    showError(code, detail);
    if (code === "expired") files = [];
    render();
  }

  async function poll(id) {
    let delay = 600;
    for (;;) {
      await new Promise((r) => setTimeout(r, delay));
      delay = Math.min(delay * 1.15, 2000);
      let st;
      try {
        const res = await fetch("/api/jobs/" + id, { cache: "no-store" });
        st = await res.json();
        if (!res.ok) return fail(st.error || "expired");
      } catch (e) { continue; } // network blip: retry
      if (st.status === "queued") showProgress(0.02, L.queued + (st.position ? " · " + fmt(L.queue_pos, { n: st.position }) : ""));
      else if (st.status === "running") showProgress(st.progress, L.processing + " " + Math.round(st.progress * 100) + " %");
      else if (st.status === "failed") return fail(st.error);
      else if (st.status === "done") return done(id, st);
    }
  }

  function done(id, st) {
    busy = false;
    progress.hidden = true;
    $$("[data-drop], [data-files], [data-opts], [data-actions], [data-editor]", root).forEach((el) => (el.hidden = true));
    result.hidden = false;
    const dl = $("[data-download]", result);
    dl.href = "/api/jobs/" + id + "/download";
    dl.setAttribute("download", st.filename);
    let meta = st.filename + " · " + size(st.size);
    if (st.before && st.after) {
      meta += " · " + (st.after < st.before
        ? fmt(L.saved, { pct: Math.round(100 * (1 - st.after / st.before)), before: size(st.before), after: size(st.after) })
        : L.not_smaller);
    }
    if (st.ocr) meta += " · " + L.ocr_used;
    $("[data-result-meta]", result).textContent = meta;
    $("[data-expires]", result).textContent = fmt(L.expires, { min: Math.max(1, Math.round(st.expires_in / 60)) });
    const prev = $("[data-preview]", result);
    if (st.text && st.text.trim()) {
      prev.hidden = false;
      $("[data-preview-text]", result).textContent = st.text;
    } else prev.hidden = true;
    dl.focus();
  }

  $("[data-copy]", result).addEventListener("click", (e) => {
    navigator.clipboard.writeText($("[data-preview-text]", result).textContent);
    e.target.textContent = L.copied;
    setTimeout(() => (e.target.textContent = L.copy), 1500);
  });

  $$("[data-reset]", root).forEach((b) => b.addEventListener("click", () => {
    files.forEach((f) => f.xhr && f.xhr.abort());
    files = []; pages = []; busy = false;
    pagesEl.innerHTML = "";
    result.hidden = true; progress.hidden = true; drop.hidden = false;
    clearError();
    render();
  }));

  render();
})();
