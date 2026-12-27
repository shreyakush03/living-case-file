// Draws one run. All text from documents or a model is set as text, never as HTML.
const ICONS = {
  understand: "M4 5h16v10H9l-4 4v-4H4z M8 9h8 M8 12h5",
  resources: "M3 6h6l2 2h10v11H3z M11 13a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0 M15.500 15l2 2",
  plan: "M12 4v5 M6 15v-3h12v3 M12 9v3 M9.500 4h5 M4 15h4v4H4z M10 15h4v4h-4z M16 15h4v4h-4z",
  evidence: "M6 3h8l4 4v14H6z M14 3v4h4 M9 12h6 M9 16h6",
  law: "M12 4v16 M7 20h10 M5 7h14 M5 7l-3 7h6z M19 7l-3 7h6z",
  check: "M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z M9 12l2 2 4-4",
  brief: "M20 4C12 4 7 9 6 18 M6 18c6 0 11-3 14-14 M4 21l2-3 M10 13h5",
}
const NAMES = { evidence: "Evidence", law: "Legal research", check: "Verification", brief: "Brief" }
const STATES = {
  waiting: "Waiting", running: "Working now", done: "Done", reused: "Kept from the earlier review",
  stale: "No longer holds in full", blocked: "Could not finish", deferred: "Put off",
}
const STANDING = {
  agreed: "Established", one_side: "One side says", disputed: "In dispute", missing: "Missing",
  law: "From a judgment", unproved: "Not proved",
}
const kept = new WeakMap()

function make(tag, name, text) {
  const node = document.createElement(tag)
  if (name) node.className = name
  if (text !== undefined) node.textContent = text
  return node
}
function icon(stage) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg")
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("class", "icon"); svg.setAttribute("aria-hidden", "true")
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path")
  path.setAttribute("d", ICONS[stage]); svg.append(path)
  return svg
}
function tone(node, stage) { node.style.setProperty("--tone", `var(--${stage})`); return node }
function label(stage, text) { const l = make("span", "label"); l.append(icon(stage), document.createTextNode(text)); return l }
function list(title, items, box) {
  if (!items.length) return
  box.append(make("h5", "", title)); const ul = make("ul")
  for (const item of items) ul.append(make("li", "", item))
  box.append(ul)
}

export default function (component) {
  const { data, parentElement } = component
  const root = parentElement.querySelector(".flow")
  const memory = kept.get(parentElement) || { open: null }
  kept.set(parentElement, memory)
  const ink = getComputedStyle(root).getPropertyValue("--st-background-color").trim()
  const rgb = ink.startsWith("#") ? [1, 3, 5].map((i) => parseInt(ink.slice(i, i + 2), 16)) : (ink.match(/\d+/g) || [255, 255, 255]).map(Number)
  root.className = "flow" + (data.small ? " small" : "") + (rgb[0] + rgb[1] + rgb[2] < 380 ? " dark" : "")

  function render() {
    const wires = document.createElementNS("http://www.w3.org/2000/svg", "svg")
    wires.setAttribute("class", "wires"); wires.setAttribute("aria-hidden", "true")
    root.replaceChildren(wires)
    const boxes = {}
    if (data.head.length && !data.small) {
      const head = make("div", "head")
      for (const h of data.head) {
        const card = tone(make("div", "stagecard" + (h.on ? "" : " off")), h.stage)
        card.append(label(h.stage, h.title), make("p", "", h.text)); head.append(card)
      }
      root.append(head)
    }
    if (data.approach === "single") {
      const lane = make("div", "lane"); lane.append(make("h4", "", "One assistant, one step at a time"))
      for (const b of data.beads) {
        const bead = tone(make("div", "bead"), b.stage); bead.append(icon(b.stage), make("span", "", b.text)); lane.append(bead)
      }
      if (!data.beads.length) lane.append(make("p", "empty", data.live ? "Reading the request" : "It used no tools."))
      root.append(lane); return
    }
    for (const row of data.rows) {
      if (row.change) { root.append(change(row.change)); continue }
      const line = make("div", "row" + (row.tasks.length > 1 ? " many" : ""))
      if (row.tasks.length > 1) line.append(make("p", "together", `${row.tasks.length} tasks, side by side`))
      const tasks = make("div", "tasks" + (row.tasks.length === 4 ? " four" : ""))
      for (const t of row.tasks) {
        const card = tone(make("button", `task ${t.status}`), t.stage)
        card.type = "button"; card.setAttribute("aria-expanded", String(memory.open === t.id))
        let state = STATES[t.status]
        if (t.points.length) state += `, ${t.points.length} ${t.points.length === 1 ? "finding" : "findings"}`
        if (t.redoes) state = `New task. ${state}`
        card.append(label(t.stage, NAMES[t.stage]), make("span", "title", t.title), make("span", "state", state))
        card.onclick = () => { memory.open = memory.open === t.id ? null : t.id; render(); wire(); if (boxes) root.querySelector(`[data-id="${t.id}"]`).focus() }
        card.dataset.id = t.id; boxes[t.id] = card; tasks.append(card)
      }
      line.append(tasks); root.append(line)
      const open = row.tasks.find((t) => t.id === memory.open)
      if (open) root.append(detail(open))
    }
    if (data.writer) {
      const card = tone(make("div", `task ${data.ended ? (data.failed ? "blocked" : "done") : data.writing ? "running" : "waiting"}`), "brief")
      card.style.cursor = "default"
      card.append(label("brief", "Brief"), make("span", "title", "Write the answer from the findings"),
        make("span", "state", data.failed ? "Could not finish" : data.ended ? "Done" : data.writing ? "Writing now" : "Waiting for the findings"))
      const line = make("div", "row"); const tasks = make("div", "tasks"); tasks.append(card); line.append(tasks); root.append(line)
      boxes.__brief = card
    }
    memory.boxes = boxes; memory.wires = wires
  }

  function change(c) {
    const box = make("div", "change"); box.append(make("h4", "", "Something changed"))
    for (const n of c.news) box.append(make("p", "", n))
    const counts = make("ul", "counts")
    const add = (n, words) => { if (n) { const li = make("li"); li.append(make("b", "", String(n)), document.createTextNode(` ${words}`)); counts.append(li) } }
    add(c.stands, c.stands === 1 ? "finding still stands" : "findings still stand")
    add(c.broken, c.broken === 1 ? "no longer holds" : "no longer hold")
    add(c.look, c.look === 1 ? "needs another look" : "need another look")
    add(c.added, c.added === 1 ? "new task" : "new tasks"); add(c.put_off, "put off")
    box.append(counts, make("p", "", c.reason)); return box
  }

  function detail(t) {
    const box = tone(make("div", "detail"), t.stage)
    const close = make("button", "close", "\u2715"); close.type = "button"; close.setAttribute("aria-label", "Close")
    close.onclick = () => { memory.open = null; render(); wire(); root.querySelector(`[data-id="${t.id}"]`)?.focus() }
    box.append(close, make("h4", "", t.title), make("p", "", t.what))
    const name = (id) => data.rows.flatMap((r) => r.tasks || []).find((x) => x.id === id)?.title || id
    if (t.why_not) box.append(make("p", "", `Put off because: ${t.why_not}`))
    if (t.redone) box.append(make("p", "", `Done again in: ${name(t.redone)}`))
    if (t.redoes) box.append(make("p", "", `Replaces: ${name(t.redoes)}`))
    box.append(make("h5", "", "When it could start"),
      make("p", "", t.after.length ? `After: ${t.after.map(name).join(", ")}` : "Straight away. It needed nothing from other tasks."))
    list("Resources given to it", t.uses, box)
    list("What it did", t.did, box)
    list("What it found", t.points.map((p) => `${p.now === "invalid" ? "No longer holds" : p.now === "reconsider" ? "Needs another look" : STANDING[p.standing]}: ${p.text}${p.note ? ` (${p.note})` : ""}`), box)
    if (!t.points.length && t.said) list("What it reported", [t.said], box)
    return box
  }

  function wire() {
    const { boxes, wires } = memory
    if (!boxes || !wires || !wires.isConnected) return
    const base = root.getBoundingClientRect()
    wires.replaceChildren()
    const used = new Set(data.edges.map((e) => e[0]))
    const parts = data.rows.flatMap((r) => r.tasks || []), last = Math.max(...parts.map((t) => t.round))
    const early = new Set(parts.filter((t) => t.round < last).map((t) => t.id))  // before a change: not joined to the brief
    const ends = data.writer ? Object.keys(boxes).filter((k) => k !== "__brief" && !used.has(k) && !early.has(k)).map((k) => [k, "__brief"]) : []
    for (const [from, to] of [...data.edges, ...ends]) {
      const a = boxes[from]?.getBoundingClientRect(), b = boxes[to]?.getBoundingClientRect()
      if (!a || !b || b.top < a.bottom) continue
      const x1 = a.left + a.width / 2 - base.left, y1 = a.bottom - base.top, x2 = b.left + b.width / 2 - base.left, y2 = b.top - base.top
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path")
      const bend = Math.min((y2 - y1) / 2, 40)
      path.setAttribute("d", `M${x1} ${y1}C${x1} ${y1 + bend} ${x2} ${y2 - bend} ${x2} ${y2}`)
      if (memory.open && (memory.open === from || memory.open === to)) path.setAttribute("class", "hot")
      wires.append(path)
    }
  }

  render(); wire()
  memory.watch?.disconnect()
  memory.watch = new ResizeObserver(() => wire()); memory.watch.observe(root)
  return () => memory.watch?.disconnect()
}
