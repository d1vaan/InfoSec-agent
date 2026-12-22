import { useState, useMemo } from "react";
import { ArrowRight, ChevronRight, Network, Search } from "lucide-react";
import {
  getCoreRowModel,
  useReactTable,
  flexRender,
  type ColumnDef,
} from "@tanstack/react-table";
import {
  context,
  levels,
  rel,
  status,
  statuses,
  type Demo,
  type Fact,
  type Finding,
  type Result,
  type Row,
} from "./model";
import { Button, Sheet } from "./components";
export function Findings({
  r,
  pick,
}: {
  r: Result;
  pick: (f: Finding) => void;
}) {
  const [filters, set] = useState(["", "", "", ""]);
  const [query, search] = useState("");
  const fields = ["Критичность", "Объект", "Стандарт", "Статус"];
  const values = (f: Finding) => [
    levels[f.severity],
    r.names[f.subject] || f.subject,
    f.rule_id.startsWith("ISO")
      ? "ISO 27001"
      : f.rule_id.startsWith("X-")
        ? "Проверки графа"
        : "ФСТЭК №17",
    status(f),
  ];
  const list = useMemo(
    () =>
      r.findings.filter(
        (f) =>
          values(f).every((v, i) => !filters[i] || filters[i] === v) &&
          [...values(f), f.rule_id, r.rules[f.rule_id].description, f.subject]
            .join(" ")
            .toLowerCase()
            .includes(query.toLowerCase()),
      ),
    [r, filters, query],
  );
  const columns = useMemo<ColumnDef<Finding>[]>(
    () => [
      {
        header: "Критичность",
        cell: ({ row }) => (
          <span className={"tag " + row.original.severity}>
            {levels[row.original.severity]}
          </span>
        ),
      },
      {
        header: "Объект",
        cell: ({ row }) => (
          <b>{r.names[row.original.subject] || row.original.subject}</b>
        ),
      },
      {
        header: "Требование",
        cell: ({ row }) => (
          <>
            {r.rules[row.original.rule_id].description}
            <small>{row.original.rule_id}</small>
          </>
        ),
      },
      { header: "Статус", cell: ({ row }) => status(row.original) },
      { id: "go", cell: () => <ChevronRight /> },
    ],
    [r],
  );
  const table = useReactTable({
    autoResetPageIndex: false,
    columns,
    data: list,
    getCoreRowModel: getCoreRowModel(),
  });
  if (!r.findings.length)
    return (
      <section className="box p-8">
        <h2>Замечаний нет</h2>Результаты по каждому требованию доступны в
        чек-листе.
      </section>
    );
  return (
    <div className="box">
      <div className="toolbar filters">
        <label className="search">
          <Search />
          <input
            placeholder="Поиск"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
        </label>
        {fields.map((field, i) => (
          <select
            key={field}
            aria-label={field}
            value={filters[i]}
            onChange={(e) =>
              set(filters.map((x, j) => (i === j ? e.target.value : x)))
            }
          >
            <option value="">{field}</option>
            {Array.from(new Set(r.findings.map((f) => values(f)[i]))).map(
              (v) => (
                <option key={v}>{v}</option>
              ),
            )}
          </select>
        ))}
      </div>
      <div className="overflow-auto">
        <table>
          <thead>
            {table.getHeaderGroups().map((h) => (
              <tr key={h.id}>
                {h.headers.map((t) => (
                  <th key={t.id}>
                    {flexRender(t.column.columnDef.header, t.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr
                key={row.original.id}
                tabIndex={0}
                onKeyDown={(e) => e.key === "Enter" && pick(row.original)}
                onClick={() => pick(row.original)}
              >
                {row.getVisibleCells().map((c) => (
                  <td key={c.id}>
                    {flexRender(c.column.columnDef.cell, c.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!list.length && (
        <button
          className="p-6 link"
          onClick={() => {
            search("");
            set(["", "", "", ""]);
          }}
        >
          Нет совпадений · Сбросить фильтры
        </button>
      )}
    </div>
  );
}
export function Checklist({ r, demo }: { r: Result; demo: Demo }) {
  return (
    <section className="box overflow-auto">
      <table>
        <thead>
          <tr>
            {["Требование", "Объект", "Статус", "Основание"].map((x) => (
              <th key={x}>{x}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {r.checklist.map((x: Row) => (
            <tr key={x.rule_id + x.asset_id}>
              <td>
                {r.rules[x.rule_id].description}
                <small>{x.rule_id}</small>
              </td>
              <td>{demo.assets[x.asset_id] || x.asset_id}</td>
              <td>{statuses[x.status]}</td>
              <td>
                {x.ci_id
                  ? r.names[x.ci_id] || x.ci_id
                  : x.reason === "no_data"
                    ? "Нет данных"
                    : x.reason === "ambiguous"
                      ? "Неоднозначность"
                      : "—"}
                <small>{x.evidence.join(", ")}</small>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
export function Detail({
  r,
  f,
  close,
  graph,
  read,
}: {
  r: Result;
  f: Finding;
  close: () => void;
  graph: () => void;
  read: (x: Fact) => void;
}) {
  const { direct, facts } = context(r, f),
    rule = r.rules[f.rule_id],
    a = r.answers[f.id];
  return (
    <Sheet name="Карточка замечания" close={close}>
      <div className="flex gap-3 items-center">
        <span className={"tag " + f.severity}>{levels[f.severity]}</span>
        {status(f)}
      </div>
      <h2 className="mt-4">{rule.description}</h2>
      <small>
        {rule.ref} · {f.rule_id}
      </small>
      <h3>Объект проверки</h3>
      {r.names[f.subject] || f.subject}
      <small>{f.subject}</small>
      <h3>Почему возникло замечание</h3>
      <p>
        {f.message ||
          (
            {
              planned:
                "Мера только запланирована. Для выполнения требования она должна быть внедрена.",
              missing:
                "В графе нет внедрения требуемой меры для этого объекта.",
              unconfirmed: "Недостаточно доказательств внедрения меры.",
            } as Record<string, string>
          )[f.status || ""] ||
          status(f)}
      </p>
      <div className="mt-4">
        <Button variant="outline" onClick={graph}>
          <Network />
          Показать на графе
        </Button>
      </div>
      <details>
        <summary>Объяснение модели и ссылки</summary>
        {a.status === "failed" ? "Объяснение недоступно" : a.summary}
        {a.claims.map((c, i) => (
          <p key={i}>
            {c.text}
            {c.cites.map((id) => {
              const src = facts.find((x) => x.id === id);
              return src ? (
                <button
                  key={id}
                  className="link block"
                  onClick={() => read(src)}
                >
                  {id} ↗
                </button>
              ) : (
                <small key={id}>{id}</small>
              );
            })}
          </p>
        ))}
        <small>{f.id}</small>
      </details>
      {[true, false].map((isDirect) => {
        const group = facts.filter((x) => direct.has(x.id) === isDirect);
        return group.length ? (
          <div key={String(isDirect)}>
            <h3>{isDirect ? "Источники оценки" : "Связанные факты"}</h3>
            {group.map((x) => (
              <button className="source" key={x.id} onClick={() => read(x)}>
                <small>
                  {x.doc} · {rel[x.relation]} <ArrowRight />
                </small>
                {x.quote}
              </button>
            ))}
          </div>
        ) : null;
      })}
      {!facts.length && <p>Нет цитат в графе.</p>}
    </Sheet>
  );
}
