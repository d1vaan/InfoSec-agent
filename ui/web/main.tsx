import { createRoot } from "react-dom/client";
import { useEffect, useState } from "react";
import {
  ShieldCheck,
  ClipboardCheck,
  ChevronRight,
  FileText,
  Check,
  Network,
  Plus,
  ArrowRight,
  LoaderCircle,
  CheckCircle2,
  Layers,
  BookOpen,
  ArrowLeft,
  Clock3,
} from "lucide-react";
import { Art, Button, Documents, Reader, Sheet } from "./components";
import { lazy, Suspense } from "react";
const Graph = lazy(() => import("./Graph").then((m) => ({ default: m.Graph })));
import { Checklist, Detail, Findings } from "./Results";
import {
  check,
  stages,
  title,
  type Demo,
  type Finding,
  type Doc,
  type Fact,
  type Result,
} from "./model";
import "@fontsource-variable/inter";
import "./style.css";
const hints: Record<string, string> = {
  S1: "Проверка полного покрытия требований и доказательств.",
  S2: "Поиск отсутствующих и неподтверждённых мер защиты.",
  S3: "Поиск противоречий между реестрами и приказами.",
};
const tabs = ["Замечания", "Чек-лист", "Граф знаний", "Документы"];
function App() {
  const [cases, save] = useState<Demo[]>([]),
    [id, choose] = useState("S2"),
    [stage, update] = useState(""),
    [detail, note] = useState(""),
    [error, warn] = useState("");
  const [history, record] = useState<Result[]>([]),
    [result, show] = useState<Result>(),
    [tab, select] = useState(0);
  const [finding, pick] = useState<Finding>(),
    [focus, zoom] = useState<Finding>(),
    [doc, read] = useState<{ d: Doc; q?: string }>();
  const [log, logView] = useState(false),
    [elapsed, time] = useState(0);
  const offline =
    "Нет связи с сервером проверки. Запустите make ui в папке InfoSec-agent и оставьте терминал открытым.";
  function loadCases() {
    warn("");
    fetch("/api/cases")
      .then((r) => r.json())
      .then((data: Demo[]) => {
        save(data);
        choose(data[0].id);
      })
      .catch(() => warn(offline));
  }
  useEffect(loadCases, []);
  const demo = cases.find((c) => c.id === id);
  const busy = !!stage;
  function navigate(r?: Result, t = 0) {
    show(r);
    if (r) choose(r.scenario_id);
    select(t);
    zoom(undefined);
    pick(undefined);
    logView(false);
    if (cases.length) warn("");
    window.scrollTo(0, 0);
  }
  async function run() {
    const start = performance.now();
    update("read");
    note("");
    warn("");
    time(0);
    const timer = setInterval(
      () => time((performance.now() - start) / 1000),
      100,
    );
    try {
      const value = await check(id, (s, d) => {
        update(s);
        note(d);
      });
      record((prev) => [value, ...prev].slice(0, 15));
      navigate(value);
    } catch (e) {
      warn(
        e instanceof TypeError
          ? offline
          : e instanceof Error
            ? e.message
            : String(e),
      );
    } finally {
      clearInterval(timer);
      update("");
    }
  }
  function source(f: Fact) {
    const d = demo?.docs.find((x) => x.id === f.doc);
    if (d) read({ d, q: f.quote });
    else warn("Исходный документ не найден");
  }
  const docs = demo && <Documents docs={demo.docs} open={(d) => read({ d })} />;
  const r = result;
  const latest = r || history[0];
  return (
    <>
      <aside>
        <div className="logo">
          <ShieldCheck size={30} />
          InfoSec
        </div>
        <button className="new" disabled={busy} onClick={() => navigate()}>
          <Plus />
          Новая проверка
        </button>
        <div className="navtitle">Рабочая область</div>
        <button
          className={!log && tab === 0 ? "active" : ""}
          disabled={busy}
          onClick={() => navigate(r)}
        >
          <ClipboardCheck />
          Проверки
        </button>
        <button
          className={log ? "active" : ""}
          disabled={busy}
          onClick={() => {
            logView(true);
            zoom(undefined);
          }}
        >
          <Clock3 />
          История<span>{history.length}</span>
        </button>
        <button
          disabled={busy}
          className={tab === 3 && !log ? "active" : ""}
          onClick={() => navigate(r, 3)}
        >
          <FileText />
          Документы
        </button>
        {latest && (
          <>
            <button
              disabled={busy}
              className={tab === 2 && !log ? "active" : ""}
              onClick={() => navigate(latest, 2)}
            >
              <Network />
              Граф знаний
            </button>
            <button
              disabled={busy}
              className={tab === 1 && !log ? "active" : ""}
              onClick={() => navigate(latest, 1)}
            >
              <BookOpen />
              Чек-лист
            </button>
          </>
        )}
        <footer>
          <div className="avatar">ИБ</div>
          <div>
            Аудитор<small>Локальный профиль</small>
          </div>
        </footer>
      </aside>
      <main>
        <header>
          <div className="flex gap-3 items-center">
            <Layers />
            <span>Проверки</span>
            <ChevronRight />
            {log
              ? "История"
              : busy
                ? "Выполнение"
                : r
                  ? "Результаты"
                  : tab === 3
                    ? "Документы"
                    : "Новая проверка"}
          </div>
          <span className="demo">
            <i />
            Демо-режим
          </span>
        </header>
        <div className="wrap">
          {error && (
            <p role="alert" className="p-4 mb-4 text-red-800 bg-red-50">
              {error}{" "}
              <button
                className="underline font-medium"
                onClick={demo ? run : loadCases}
              >
                {demo ? "Повторить проверку" : "Загрузить сценарии"}
              </button>
            </p>
          )}
          {!demo && !error && <LoaderCircle className="animate-spin" />}
          {demo &&
            (busy ? (
              <section className="progress box">
                <h1>{demo.name}</h1>
                <p>Проверка выполняется · {elapsed.toFixed(1)} с</p>
                {Object.entries(stages).map(([k, v], i) => (
                  <div
                    className={
                      i <= Object.keys(stages).indexOf(stage) ? "past" : ""
                    }
                    key={k}
                  >
                    {k === stage ? (
                      <LoaderCircle className="animate-spin" />
                    ) : i < Object.keys(stages).indexOf(stage) ? (
                      <CheckCircle2 />
                    ) : (
                      <Clock3 />
                    )}
                    {v}
                  </div>
                ))}
                <small aria-live="polite">{detail}</small>
              </section>
            ) : log ? (
              <>
                <h1>История проверок</h1>
                <p>
                  До 15 последних запусков в этой вкладке. При обновлении
                  страницы история очистится.
                </p>
                <section className="box mt-6">
                  {history.map((x, i) => (
                    <button key={i} className="doc" onClick={() => navigate(x)}>
                      <ClipboardCheck />
                      <div className="grow">
                        {cases.find((c) => c.id === x.scenario_id)?.name}
                        <small>{x.run}</small>
                      </div>
                      Замечания · {x.findings.length}
                      <ChevronRight />
                    </button>
                  ))}
                  {!history.length && (
                    <div className="p-6">
                      Здесь появятся завершённые проверки.
                    </div>
                  )}
                </section>
              </>
            ) : r ? (
              <>
                <div className="flex justify-between items-center gap-3 flex-wrap">
                  <div>
                    <h1>{demo.name}</h1>
                    <p className="flex gap-2 items-center">
                      <CheckCircle2 className="text-teal-600" />
                      Проверка завершена · {demo.docs.length} док. · Записанные
                      ответы модели
                    </p>
                  </div>
                  <Button variant="outline" onClick={() => navigate()}>
                    <Plus />
                    Новая проверка
                  </Button>
                </div>
                {r.quarantined > 0 && (
                  <p>Исключено фрагментов: {r.quarantined}</p>
                )}
                <div className="stats">
                  {[
                    [
                      "Покрытие требований",
                      Math.round(r.coverage.coverage * 100) + "%",
                    ],
                    [
                      "Полнота данных",
                      Math.round(r.coverage.data_coverage * 100) + "%",
                    ],
                    ["Замечания", r.findings.length],
                    [
                      "Высокая критичность",
                      r.findings.filter((x) => x.severity === "high").length,
                    ],
                  ].map(([k, v]) => (
                    <section className="box" key={k}>
                      <small>{k}</small>
                      <strong>{v}</strong>
                    </section>
                  ))}
                </div>
                <nav>
                  {tabs.map((t, i) => (
                    <button
                      className={tab === i ? "on" : ""}
                      key={t}
                      onClick={() => select(i)}
                    >
                      {t}
                    </button>
                  ))}
                </nav>
                {tab === 0 ? (
                  <Findings r={r} pick={pick} />
                ) : tab === 1 ? (
                  <Checklist r={r} demo={demo} />
                ) : tab === 2 ? (
                  <Suspense fallback={<p>Загрузка графа…</p>}>
                    <Graph
                      r={r}
                      focus={focus}
                      clear={() => zoom(undefined)}
                      read={source}
                    />
                  </Suspense>
                ) : (
                  docs
                )}
                {finding && (
                  <Detail
                    f={finding}
                    r={r}
                    close={() => pick(undefined)}
                    read={source}
                    graph={() => {
                      zoom(finding);
                      pick(undefined);
                      select(2);
                    }}
                  />
                )}
              </>
            ) : tab === 3 ? (
              <>
                <button className="link mb-4" onClick={() => navigate()}>
                  <ArrowLeft />К выбору сценария
                </button>
                <h1>{demo.name}</h1>
                <div className="mt-6">{docs}</div>
              </>
            ) : (
              <>
                <h1>Новая проверка</h1>
                <p>
                  Выберите систему для аудита. Проверка пройдёт локально на
                  подготовленных документах.
                </p>
                <div className="cases">
                  {cases.map((c) => (
                    <button
                      key={c.id}
                      aria-pressed={c.id === id}
                      className={"box case " + (c.id === id ? "chosen" : "")}
                      onClick={() => choose(c.id)}
                    >
                      <Art id={c.id} />
                      <span className="radio">{c.id === id && <Check />}</span>
                      <div>
                        <h2>{c.name}</h2>
                        <p>{hints[c.id]}</p>
                        <small>
                          <FileText />
                          {c.docs.length} док. <Network />
                          {Object.keys(c.assets).length} активов
                        </small>
                      </div>
                    </button>
                  ))}
                </div>
                <div className="launch">
                  <div>
                    <b>{demo.name}</b>
                    <small>
                      Ответы модели записаны заранее · Без затрат на API
                    </small>
                  </div>
                  <Button onClick={run}>
                    Запустить проверку <ArrowRight />
                  </Button>
                </div>
                <Documents
                  key={demo.id}
                  docs={demo.docs}
                  open={(d) => read({ d })}
                />
              </>
            ))}
        </div>
      </main>
      {doc && (
        <Sheet name="Исходный документ" close={() => read(undefined)}>
          <Reader doc={doc.d} quote={doc.q} />
        </Sheet>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
