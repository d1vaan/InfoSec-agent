export type Doc = {
  id: string;
  path: string;
  text: string;
  date: string | null;
  kind: string;
};
export type Demo = {
  id: string;
  name: string;
  assets: Record<string, string>;
  docs: Doc[];
};
export type Fact = {
  source: string;
  target: string;
  relation: string;
  id: string;
  doc: string;
  quote: string;
};
export type Finding = {
  id: string;
  subject: string;
  severity: string;
  status: string | null;
  rule_id: string;
  justified_by: string[];
  message: string | null;
};
export type Row = {
  asset_id: string;
  rule_id: string;
  status: string;
  ci_id: string | null;
  evidence: string[];
  reason: string | null;
};
export type Result = {
  scenario_id: string;
  run: string;
  names: Record<string, string>;
  facts: Fact[];
  quarantined: number;
  checklist: Row[];
  findings: Finding[];
  coverage: { coverage: number; data_coverage: number };
  rules: Record<
    string,
    {
      description: string;
      ref: string | null;
      require: { control: string } | null;
    }
  >;
  answers: Record<
    string,
    {
      summary: string;
      status: string;
      claims: { text: string; cites: string[] }[];
    }
  >;
};
export const levels: Record<string, string> = {
  high: "Высокая",
  medium: "Средняя",
  low: "Низкая",
  critical: "Критическая",
  info: "Информация",
};
export const statuses: Record<string, string> = {
  planned: "Запланировано",
  compliant: "Выполнено",
  unknown: "Недостаточно данных",
  missing: "Отсутствует",
  unconfirmed: "Не подтверждено",
  failed: "Не выполнено",
  "X-CONTRADICTION": "Противоречие",
  "X-UNCONFIRMED": "Не подтверждено",
  "X-UNCLASSIFIED": "Зона не указана",
};
export const rel: Record<string, string> = {
  protects: "Защищает",
  instanceOf: "Реализует",
  inZone: "Зона",
  runsOn: "Развёрнут на",
  processes: "Обрабатывает",
  evidencedBy: "Подтверждено",
};
export const status = (f: Finding) =>
  statuses[f.status || f.rule_id] || "Проверить";
export const title = (d: Doc) =>
  d.text.match(/^# +(.+)$/m)?.[1] || d.path.split("/").pop()!;
export const stages: Record<string, string> = {
  read: "Чтение документов",
  extract: "Извлечение фактов",
  resolve: "Сопоставление сущностей",
  graph: "Построение графа",
  validate: "Проверка структуры графа",
  assess: "Оценка требований",
  explain: "Подготовка объяснений",
  report: "Сборка результатов",
};
export function context(r: Result, f: Finding) {
  const direct = new Set([
    ...f.justified_by,
    ...r.answers[f.id].claims.flatMap((c) => c.cites),
  ]);
  const ci = r.checklist.find(
    (x) => x.rule_id === f.rule_id && x.asset_id === f.subject,
  )?.ci_id;
  const facts = r.facts.filter(
    (x) => direct.has(x.id) || x.source === f.subject || x.source === ci,
  );
  return {
    direct,
    facts: facts.sort(
      (a, b) => Number(direct.has(b.id)) - Number(direct.has(a.id)),
    ),
  };
}
export async function check(
  code: string,
  onStage: (s: string, d: string) => void,
): Promise<Result> {
  const response = await fetch("/api/checks/" + code, { method: "POST" });
  if (!response.ok || !response.body) throw Error("Сервер не принял запрос");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) throw Error("Соединение прервано");
    const frames = (pending + value).split("\n\n");
    pending = frames.pop()!;
    for (const frame of frames) {
      const e = JSON.parse(frame.slice(6));
      if (e.error) throw Error(e.error);
      if (e.result) return e.result;
      onStage(e.stage, e.detail);
    }
  }
}
