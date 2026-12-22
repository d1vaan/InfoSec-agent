import { useEffect, useRef, useState } from "react";
import cytoscape from "cytoscape";
import { Maximize2, Minus, Plus, Expand, Shrink } from "lucide-react";
import {
  context,
  rel,
  status,
  type Result,
  type Fact,
  type Finding,
} from "./model";
const types: Record<string, [string, string]> = {
  asset: ["Актив", "#2563eb"],
  ci: ["Внедрение", "#0d9488"],
  ctl: ["Мера", "#7953c4"],
  cat: ["Данные", "#d97706"],
  zone: ["Зона", "#52667d"],
  ev: ["Свидетельство", "#429d48"],
  req: ["Требование", "#9333ea"],
  fnd: ["Замечание", "#db4157"],
};
const kind = (id: string) => types[id.split(":")[0]] ?? ["Узел", "#475569"];
type Link = { source: string; target: string; verb: string; refs: Fact[] };
function relations(
  facts: Fact[],
  rows: Finding[],
  checks: Result["checklist"],
) {
  const map = new Map<string, Link>();
  function add(source: string, target: string, verb: string, fact?: Fact) {
    const k = JSON.stringify([source, target, verb]);
    if (!map.has(k)) map.set(k, { source, target, verb, refs: [] });
    if (fact) map.get(k)!.refs.push(fact);
  }
  const unconfirmed = new Set(
    rows.filter((r) => r.rule_id === "X-UNCONFIRMED").map((r) => r.subject),
  );
  for (const f of facts) {
    const state = checks.find(
      (x) => x.ci_id === f.source && x.asset_id === f.target,
    )?.status;
    const protection =
      state === "planned"
        ? "запланировано для"
        : state === "compliant"
          ? "защищает"
          : state === "unconfirmed" || unconfirmed.has(f.source)
            ? "заявлено для"
            : "объект защиты";
    add(
      f.source,
      f.target,
      (
        {
          protects: protection,
          instanceOf: "тип меры",
          inZone: "входит в зону",
          runsOn: "развёрнут на",
          evidencedBy: "подтверждается",
        } as Record<string, string>
      )[f.relation] ??
        rel[f.relation]?.toLowerCase() ??
        f.relation,
      f,
    );
  }
  for (const f of rows) {
    add(f.id, f.subject, "относится к");
    add(f.id, "req:" + f.rule_id, "выявлено по правилу");
  }
  return [...map.values()];
}

// Spring attraction along actual edges, repulsion between nodes, weak gravity for
// disconnected components. Fixed initial positions keep the same run reproducible.
function layout(ids: string[], links: Link[]) {
  const points = ids.map((id, i) => ({
    id,
    x: 80 * Math.sqrt(i) * Math.cos(i * 2.4),
    y: 65 * Math.sqrt(i) * Math.sin(i * 2.4),
    vx: 0,
    vy: 0,
  }));
  const byId = new Map(points.map((p) => [p.id, p]));
  const pairs = links.map((l) => [byId.get(l.source)!, byId.get(l.target)!]);
  function push(
    a: (typeof points)[number],
    b: (typeof points)[number],
    spring: boolean,
  ) {
    const x = b.x - a.x,
      y = b.y - a.y,
      d = Math.max(Math.hypot(x, y), 1);
    const force =
      (spring
        ? (d - 158) * 0.085
        : -64000 / (d * d) - Math.max(0, 135 - d) * 0.23) / d;
    a.vx += x * force;
    a.vy += y * force;
    b.vx -= x * force;
    b.vy -= y * force;
  }
  for (let step = 0; step < 360; step++) {
    for (let i = 0; i < points.length; i++)
      for (let j = 0; j < i; j++) push(points[i], points[j], false);
    for (const [a, b] of pairs) push(a, b, true);
    for (const p of points) {
      p.vx = p.vx * 0.72 - p.x * 0.004;
      p.vy = p.vy * 0.72 - p.y * 0.011;
      const k = Math.min(
        1,
        ((1 - step / 360) * 28) / Math.max(1, Math.hypot(p.vx, p.vy)),
      );
      p.x += p.vx * k;
      p.y += p.vy * k;
    }
  }
  return points;
}

function drawLabels(
  g: cytoscape.Core,
  canvas: HTMLCanvasElement,
  active: string,
  scale: number,
) {
  const w = g.width(),
    h = g.height(),
    ratio = window.devicePixelRatio || 1;
  if (
    canvas.width !== Math.round(w * ratio) ||
    canvas.height !== Math.round(h * ratio)
  ) {
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
  }
  const c = canvas.getContext("2d")!;
  c.setTransform(ratio, 0, 0, ratio, 0, 0);
  c.clearRect(0, 0, w, h);
  c.textAlign = "center";
  c.textBaseline = "middle";
  const z = g.zoom() * scale;
  const nodes = g.nodes(":visible").toArray();
  const occupied = nodes.map((n) => {
    const { x, y } = n.renderedPosition(),
      r = n.renderedWidth() / 2 + 2;
    return { x, y, rx: r, ry: r };
  });
  const nearby = active ? g.getElementById(active).closedNeighborhood() : null;
  const rank = (n: cytoscape.NodeSingular) =>
    n.id() === active
      ? 0
      : nearby?.contains(n)
        ? 1
        : n.id().startsWith("asset:")
          ? 2
          : 3;
  function place(
    text: string,
    x: number,
    y: number,
    r: number,
    font: number,
    edge: boolean,
    color: string,
  ) {
    c.font =
      (edge ? "500 " : "600 ") + font + 'px "Inter Variable", sans-serif';
    const limit = font * (edge ? 16 : z < 0.72 ? 8 : 11);
    const lines: string[] = [];
    for (const part of text.split(" ")) {
      const prev = lines.at(-1);
      if (prev && c.measureText(prev + " " + part).width < limit)
        lines[lines.length - 1] += " " + part;
      else lines.push(part);
    }
    const rx = Math.max(...lines.map((l) => c.measureText(l).width)) / 2 + 4,
      ry = lines.length * font * 0.6 + 3;
    const candidates = edge
      ? [[x, y]]
      : [
          [x, y + r + ry],
          [x, y - r - ry],
          [x + r + rx, y],
          [x - r - rx, y],
          ...[-1, 1].flatMap((dx) =>
            [-1, 1].map((dy) => [x + dx * rx * 0.75, y + dy * (ry + r)]),
          ),
        ];
    for (const [cx, cy] of candidates) {
      if (cx < rx || cx > w - rx || cy < ry || cy > h - ry) continue;
      if (
        occupied.some(
          (b) =>
            Math.abs(b.x - cx) < b.rx + rx + 1 &&
            Math.abs(b.y - cy) < b.ry + ry + 1,
        )
      )
        continue;
      occupied.push({ x: cx, y: cy, rx, ry });
      c.fillStyle = "rgba(255,255,255,.96)";
      c.fillRect(cx - rx, cy - ry, rx * 2, ry * 2);
      c.fillStyle = color;
      lines.forEach((l, i) =>
        c.fillText(l, cx, cy + (i - (lines.length - 1) / 2) * font * 1.2),
      );
      return true;
    }
    return false;
  }
  for (const n of nodes.sort((a, b) => rank(a) - rank(b))) {
    if ((nearby && !nearby.contains(n)) || (rank(n) > 2 && z < 0.72)) continue;
    const { x, y } = n.renderedPosition();
    place(
      n.data("name"),
      x,
      y,
      n.renderedWidth() / 2 + 3,
      Math.max(12, Math.min(30, 15 * z)),
      false,
      n.id() === active ? "#184cb2" : "#132742",
    );
  }
  for (const e of g.edges(":visible").toArray()) {
    if (nearby ? !nearby.contains(e) : z < 1) continue;
    const a = e.source().renderedPosition(),
      b = e.target().renderedPosition();
    for (const t of [0.5, 0.38, 0.62, 0.28, 0.72]) {
      if (
        place(
          e.data("verb"),
          a.x + (b.x - a.x) * t,
          a.y + (b.y - a.y) * t,
          0,
          Math.max(11, Math.min(22, 12 * z)),
          true,
          "#325993",
        )
      )
        break;
    }
  }
}

export function Graph({
  r,
  focus,
  clear,
  read,
}: {
  r: Result;
  focus?: Finding;
  clear: () => void;
  read: (f: Fact) => void;
}) {
  const box = useRef<HTMLDivElement>(null),
    overlay = useRef<HTMLCanvasElement>(null),
    cy = useRef<cytoscape.Core>();
  const [large, setLarge] = useState(false),
    [size, setSize] = useState(1),
    [percent, setPercent] = useState(100);
  const [selected, select] = useState(focus?.subject || ""),
    [local, setLocal] = useState(false),
    [hidden, hide] = useState<string[]>([]);
  const facts = focus ? context(r, focus).facts : r.facts,
    rows = focus ? [focus] : r.findings;
  const links = relations(facts, rows, r.checklist);
  const ids = Array.from(new Set(links.flatMap((l) => [l.source, l.target])));
  const label = (id: string) => {
    const f = rows.find((x) => x.id === id);
    return f
      ? status(f) + " · " + f.rule_id
      : r.names[id] || id.replace(/^\w+:/, "");
  };
  const shown = ids.filter((id) => !hidden.includes(id.split(":")[0]));
  const related = links.filter(
    (l) => l.source === selected || l.target === selected,
  );
  const visible = local
    ? shown.filter((id) =>
        related.some((l) => l.source === id || l.target === id),
      )
    : shown;
  const hover = useRef(""),
    chosen = useRef(selected),
    factor = useRef(size);
  const paint = useRef(() => {});
  useEffect(() => {
    const area = box.current!;
    const points = layout(ids, links);
    const g = cytoscape({
      container: area,
      boxSelectionEnabled: false,
      layout: { name: "preset", fit: false },
      elements: [
        ...points.map(({ id, x, y }) => ({
          position: { x: x * 1.45, y },
          data: {
            id,
            name: label(id),
            color: kind(id)[1],
            diam: id.startsWith("asset:") ? 46 : 33,
          },
        })),
        ...links.map(({ source, target, verb }) => ({
          data: { source, target, verb },
        })),
      ],
      style: [
        {
          selector: "node",
          style: {
            shape: "ellipse",
            width: "data(diam)",
            height: "data(diam)",
            "background-color": "data(color)",
            "border-width": 2,
            "border-color": "white",
          },
        },
        {
          selector: "edge",
          style: {
            width: 1.9,
            "curve-style": "bezier",
            "line-color": "#9caec6",
            "target-arrow-color": "#607b9f",
            "target-arrow-shape": "triangle",
            "arrow-scale": 1.2,
          },
        },
        { selector: ".dim", style: { opacity: 0.13 } },
        {
          selector: "edge.lit",
          style: {
            width: 2.6,
            "line-color": "#4076ce",
            "target-arrow-color": "#285ab2",
          },
        },
        {
          selector: "node.lit",
          style: { "border-width": 4, "border-color": "#102950" },
        },
      ],
      minZoom: 0.06,
      maxZoom: 5,
    });
    cy.current = g;
    let frame = 0;
    const repaint = () => {
      if (!frame)
        frame = requestAnimationFrame(() => {
          frame = 0;
          drawLabels(
            g,
            overlay.current!,
            hover.current || chosen.current,
            factor.current,
          );
        });
    };
    const highlight = () => {
      const id = hover.current || chosen.current;
      g.batch(() => {
        g.elements().removeClass("dim lit");
        if (id) {
          const n = g.getElementById(id);
          g.elements().difference(n.closedNeighborhood()).addClass("dim");
          n.addClass("lit");
          n.connectedEdges().addClass("lit");
        }
      });
      repaint();
    };
    paint.current = highlight;
    g.on("mouseover", "node", (e) => {
      hover.current = e.target.id();
      highlight();
      area.style.cursor = "grab";
    });
    g.on("mouseout", "node", () => {
      hover.current = "";
      highlight();
      area.style.cursor = "";
    });
    g.on("tap", "node", (e) => {
      select(e.target.id());
      setLocal(false);
    });
    g.on("tap", (e) => {
      if (e.target === g) {
        select("");
        setLocal(false);
      }
    });
    g.on("zoom pan position", repaint);
    g.on("zoom", () => setPercent(Math.round(g.zoom() * 100)));
    const resize = new ResizeObserver(() => {
      g.resize();
      g.fit(g.nodes(":visible"), 46);
      repaint();
    });
    resize.observe(area);
    return () => {
      resize.disconnect();
      cancelAnimationFrame(frame);
      hover.current = "";
      g.destroy();
    };
  }, [r, focus]);
  useEffect(() => {
    chosen.current = selected;
    factor.current = size;
    const g = cy.current!;
    g.batch(() =>
      g.nodes().forEach((n) => {
        const d = size * n.data("diam");
        n.style({ width: d, height: d });
      }),
    );
    paint.current();
  }, [selected, size, r, focus]);
  const key = visible.join("|");
  useEffect(() => {
    const g = cy.current!;
    g.batch(() =>
      g.nodes().forEach((n) => {
        n.style("display", visible.includes(n.id()) ? "element" : "none");
      }),
    );
    if (visible.length) g.fit(g.nodes(":visible"), 46);
    hover.current = "";
    paint.current();
  }, [key, r, focus]);
  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setLarge(false);
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  const show = (id: string) => {
    select(id);
    setLocal(false);
    const g = cy.current!;
    if (id) {
      g.zoom(Math.max(1, g.zoom()));
      g.center(g.getElementById(id));
    } else g.fit(g.nodes(":visible"), 46);
  };
  const zoom = (k?: number) => {
    const g = cy.current!;
    g.zoom({
      level: k ? Math.max(0.06, Math.min(5, g.zoom() * k)) : 1,
      renderedPosition: selected
        ? g.getElementById(selected).renderedPosition()
        : { x: g.width() / 2, y: g.height() / 2 },
    });
  };
  return (
    <section className={"box graph-panel" + (large ? " expanded" : "")}>
      <div className="toolbar">
        <h2>{focus ? "Обоснование · " + focus.rule_id : "Граф знаний"}</h2>
        {focus && (
          <button
            className="link"
            onClick={() => {
              select("");
              setLocal(false);
              hide([]);
              clear();
            }}
          >
            Весь граф
          </button>
        )}
        <select
          aria-label="Узел"
          value={selected}
          onChange={(e) => show(e.target.value)}
        >
          <option value="">Все узлы · {shown.length}</option>
          {shown.map((id) => (
            <option key={id} value={id}>
              {kind(id)[0]} · {label(id)}
            </option>
          ))}
        </select>
        <select
          aria-label="Размер элементов"
          value={size}
          onChange={(e) => setSize(Number(e.target.value))}
        >
          <option value={1}>Обычный</option>
          <option value={1.3}>Крупный</option>
          <option value={1.6}>Очень крупный</option>
        </select>
        <button
          aria-label={large ? "Свернуть" : "Развернуть граф"}
          onClick={() => setLarge(!large)}
        >
          {large ? <Shrink /> : <Expand />}
        </button>
      </div>
      <div className="legend">
        {Object.entries(types)
          .filter(([k]) => ids.some((id) => id.startsWith(k + ":")))
          .map(([k, [name, color]]) => (
            <button
              key={k}
              aria-pressed={!hidden.includes(k)}
              onClick={() => {
                if (selected.startsWith(k + ":")) select("");
                setLocal(false);
                hide(
                  hidden.includes(k)
                    ? hidden.filter((v) => v !== k)
                    : [...hidden, k],
                );
              }}
            >
              <i style={{ background: color }} />
              {name}
            </button>
          ))}
      </div>
      <div className="relative">
        <div className="graph" ref={box} />
        <canvas className="graph-labels" ref={overlay} />
        {!visible.length && (
          <button
            className="absolute inset-0 link justify-center"
            onClick={() => hide([])}
          >
            Показать все типы
          </button>
        )}
      </div>
      <div className="graph-controls">
        <span>
          Наведите на узел для подсветки связей. Кликните для просмотра
          источников.
        </span>
        <div className="zoom">
          <button aria-label="Уменьшить" onClick={() => zoom(1 / 1.4)}>
            <Minus />
          </button>
          <button aria-label="Масштаб 100%" onClick={() => zoom()}>
            {percent}%
          </button>
          <button aria-label="Увеличить" onClick={() => zoom(1.4)}>
            <Plus />
          </button>
          <button
            aria-label="Вписать"
            onClick={() => cy.current!.fit(cy.current!.nodes(":visible"), 46)}
          >
            <Maximize2 />
          </button>
        </div>
      </div>
      {selected && (
        <div className="p-5 border-t border-slate-200">
          <div className="flex flex-wrap gap-3 justify-between">
            <b>
              {kind(selected)[0]} · {label(selected)}
            </b>
            <button className="link" onClick={() => setLocal(!local)}>
              {local ? "Вернуть все связи" : "Только соседи"}
            </button>
          </div>
          <small>{selected}</small>
          {rows
            .filter((f) =>
              [f.id, f.subject, "req:" + f.rule_id].includes(selected),
            )
            .map((f) => (
              <p key={f.id}>
                <b>{status(f)}</b> · {r.rules[f.rule_id].description} ·{" "}
                {label(f.subject)}
                <small>
                  {r.rules[f.rule_id].ref} {f.rule_id}
                </small>
              </p>
            ))}
          {related.map((l) => (
            <div
              className="graph-relation"
              key={JSON.stringify([l.source, l.target, l.verb])}
            >
              <button
                onClick={() => {
                  show(l.source === selected ? l.target : l.source);
                  hide([]);
                }}
              >
                {label(l.source)} <b>{l.verb}</b> {label(l.target)}
              </button>
              {l.refs.map((x) => (
                <button key={x.id} className="source" onClick={() => read(x)}>
                  {x.quote}
                  <small>{x.doc} · Открыть цитату ↗</small>
                </button>
              ))}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
