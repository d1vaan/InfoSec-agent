import {
  useState,
  useEffect,
  useRef,
  type ReactNode,
  type ComponentProps,
} from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Slot } from "@radix-ui/react-slot";
import { cva } from "class-variance-authority";
import { twMerge } from "tailwind-merge";
import { clsx } from "clsx";
import { ArrowUpRight, FileText, Search, X } from "lucide-react";
import { type Doc, title } from "./model";
const variants = cva(
  "inline-flex items-center justify-center gap-2 rounded-lg px-4 h-10 font-medium transition-colors disabled:opacity-50",
  {
    variants: {
      variant: {
        default: "bg-blue-600 text-white hover:bg-blue-700 shadow-sm",
        outline:
          "border border-slate-200 bg-white hover:bg-slate-50 text-slate-700",
      },
    },
    defaultVariants: { variant: "default" },
  },
);
export function Button({
  asChild,
  variant,
  className,
  ...props
}: ComponentProps<"button"> & {
  asChild?: boolean;
  variant?: "default" | "outline";
}) {
  const Tag = asChild ? Slot : "button";
  return (
    <Tag
      className={twMerge(clsx(variants({ variant }), className))}
      {...props}
    />
  );
}
export function Sheet({
  name,
  close,
  children,
}: {
  name: string;
  close: () => void;
  children: ReactNode;
}) {
  return (
    <Dialog.Root open onOpenChange={(v) => !v && close()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-slate-950/35 z-30" />
        <Dialog.Content aria-describedby={undefined} className="drawer">
          <header>
            <Dialog.Title>{name}</Dialog.Title>
            <Dialog.Close aria-label="Закрыть">
              <X />
            </Dialog.Close>
          </header>
          <div className="p-6">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export function Documents({
  docs,
  open,
}: {
  docs: Doc[];
  open: (d: Doc) => void;
}) {
  const [q, set] = useState("");
  const list = docs.filter((d) =>
    (title(d) + " " + d.path).toLowerCase().includes(q.toLowerCase()),
  );
  return (
    <section className="box">
      <div className="toolbar">
        <h2>
          Документы <span className="count">{docs.length}</span>
        </h2>
        <label className="search">
          <Search />
          <input
            value={q}
            onChange={(e) => set(e.target.value)}
            placeholder="Найти документ"
          />
        </label>
      </div>
      {list.map((d) => (
        <button className="doc" key={d.id} onClick={() => open(d)}>
          <FileText />
          <div className="grow">
            {title(d)}
            <small>{d.path}</small>
          </div>
          <small>{d.date?.split("-").reverse().join(".")}</small>
          <ArrowUpRight />
        </button>
      ))}
      {!list.length && <p className="p-6">Нет совпадений</p>}
    </section>
  );
}
export function Reader({ doc, quote }: { doc: Doc; quote?: string }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    ref.current?.scrollIntoView({ block: "center" });
  }, [doc, quote]);
  const pattern = quote
    ?.trim()
    .split(/\s+/)
    .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("\\s+");
  const match = pattern ? doc.text.match(new RegExp(pattern)) : null;
  const index = match?.index ?? -1;
  return (
    <>
      <h2>{title(doc)}</h2>
      <small>
        {doc.path} · {doc.id}
      </small>
      <article>
        {index < 0 ? (
          <>
            {quote && (
              <p>Точное совпадение не найдено. Цитата графа — {quote}</p>
            )}
            {doc.text}
          </>
        ) : (
          <>
            {doc.text.slice(0, index)}
            <mark ref={ref}>{match![0]}</mark>
            {doc.text.slice(index + match![0].length)}
          </>
        )}
      </article>
    </>
  );
}
export function Art({ id }: { id: string }) {
  const color = id === "S2" ? "#306def" : id === "S3" ? "#8558db" : "#0a9985";
  const block = (x: number, y: number, w: number, h: number) => (
    <g
      transform={"translate(" + x + " " + y + ")"}
      stroke={color}
      strokeWidth="1.3"
      strokeLinejoin="round"
    >
      <path
        fill="white"
        d={
          "M0 0 l" +
          w +
          " " +
          -w / 2 +
          " " +
          w +
          " " +
          w / 2 +
          " v" +
          h +
          " l-" +
          w +
          " " +
          w / 2 +
          " -" +
          w +
          " -" +
          w / 2 +
          "Z"
        }
      />
      <path
        fill={color}
        opacity=".22"
        d={
          "M" +
          w +
          " " +
          w / 2 +
          " l" +
          w +
          " -" +
          w / 2 +
          "v" +
          h +
          "l-" +
          w +
          " " +
          w / 2 +
          "Z"
        }
      />
      <path
        fill="none"
        d={
          "M0 0 l" +
          w +
          " " +
          w / 2 +
          " " +
          w +
          " -" +
          w / 2 +
          " M" +
          w +
          " " +
          w / 2 +
          "v" +
          h
        }
      />
      <path strokeWidth="3" d="M5 7l5 2.5" />
    </g>
  );
  return (
    <svg className="art" viewBox="0 0 300 105" style={{ color }} aria-hidden>
      <defs>
        <pattern id={id} width="36" height="18" patternUnits="userSpaceOnUse">
          <path
            d="M0 0L36 18M36 0L0 18"
            stroke={color}
            opacity=".15"
            fill="none"
          />
        </pattern>
      </defs>
      <rect width="300" height="105" fill={"url(#" + id + ")"} />
      <path
        d="M0 72L55 45L152 93L259 40L300 60M80 105L215 38L260 60L300 40"
        stroke={color}
        strokeDasharray="4 3"
        fill="none"
      />
      {id === "S2" ? (
        <>
          {block(112, 62, 38, 10)}
          {block(112, 43, 38, 10)}
          {block(112, 24, 38, 10)}
        </>
      ) : id === "S3" ? (
        <>
          {block(129, 25, 21, 21)}
          {block(92, 45, 21, 21)}
          {block(166, 45, 21, 21)}
          {block(129, 65, 21, 21)}
        </>
      ) : (
        <>
          {block(108, 58, 42, 10)}
          <g transform="translate(125 10)" stroke={color} strokeWidth="2">
            <path
              d="M25 0Q35 10 50 10V30Q50 50 25 63Q0 50 0 30V10Q15 10 25 0Z"
              fill="white"
            />
            <path d="M13 30L22 39L38 21" fill="none" strokeWidth="4" />
          </g>
        </>
      )}
      {[55, 215, 260].map((x, i) => (
        <circle key={x} cx={x} cy={[45, 38, 60][i]} r="3" fill={color} />
      ))}
    </svg>
  );
}
