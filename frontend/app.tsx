import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { settings } from "./settings";
import { date, percent, rub } from "./format";
const { colors, markets } = settings;
const feeNames: Record<string, string> = {
  commission: "Комиссия",
  logistics: "Логистика",
  advertising: "Реклама",
};
const keys = Object.keys(feeNames);
const moneyInput = {
  type: "text",
  inputMode: "decimal",
  pattern: "[0-9]{1,20}([.,][0-9]{1,2})?",
  title: "Сумма в рублях, например 1234,56",
} as const;
type Line = { id: number; qty: number; price: number; at: number };
type Lot = Line & { product_name: string; value: number };
type Sale = Line & {
  product_name: string;
  market: string;
  profit: number;
  revenue: number;
  expense: number;
  cost: number;
  margin: number | null;
};
type Detail = Sale & {
  fees: Record<string, number>;
  fifo: (Line & { value: number })[];
};
type Group = {
  name: string;
  margin: number | null;
  profit: number;
  relative_profit_pct: number;
};
type Overview = {
  sales: Sale[];
  by_product: Group[];
  by_market: Group[];
  expenses: {
    category: string;
    amount: number;
    start_pct: number;
    end_pct: number;
  }[];
  sold_qty: number;
  margin: number | null;
  totals: Record<string, number>;
};
const pages = ["Обзор", "Продажи", "Поступления", "Остатки"];
type Sort = { key: string; direction: "ascending" | "descending" };
const saleFields: Record<string, string> = {
  Дата: "at",
  Товар: "product_name",
  Площадка: "market",
  "Кол-во": "qty",
  Выручка: "revenue",
  FIFO: "cost",
  Расходы: "expense",
  Прибыль: "profit",
  Маржа: "margin",
};

function useResource<T>(path: string | null, revision = 0, dataKey = path) {
  const [result, setResult] = useState<{
    path: string;
    dataKey: string | null;
    revision: number;
    data?: T;
    error?: string;
  }>();
  useEffect(() => {
    if (!path) {
      setResult(undefined);
      return;
    }
    const controller = new AbortController();
    fetch(settings.apiBase + path, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw Error();
        return response.json();
      })
      .then((data) => {
        if (!controller.signal.aborted)
          setResult({ path, dataKey, revision, data });
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setResult({
            path,
            dataKey,
            revision,
            error: "Ошибка загрузки данных",
          });
      });
    return () => controller.abort();
  }, [path, revision, dataKey]);
  // При смене порядка строк оставляем текущий отчёт до получения ответа.
  if (
    !path ||
    !result ||
    result.dataKey !== dataKey ||
    result.revision !== revision
  )
    return undefined;
  if (result.path !== path && !result.data) return undefined;
  return { ...result, pending: result.path !== path };
}

function App() {
  const [page, P] = useState(0),
    [start, S] = useState(settings.start),
    [end, E] = useState(settings.end),
    [market, M] = useState("all");
  const [group, G] = useState(0),
    [panel, B] = useState(""),
    [saleId, H] = useState<number>(),
    [alert, A] = useState(""),
    [rev, R] = useState(0),
    [busy, W] = useState(false);
  const [sorts, setSorts] = useState<Record<number, Sort>>({
    0: { key: "Дата", direction: "ascending" },
    2: { key: "Поступление", direction: "ascending" },
    3: { key: "Поступление", direction: "ascending" },
  });
  const table = page < 2 ? 0 : page;
  const sort = sorts[table];
  const valid = end && (page === 3 || (start && start <= end));
  const period = new URLSearchParams({ start, end });
  const filters = new URLSearchParams({ start, end, market });
  const overviewParams = new URLSearchParams({
    start,
    end,
    market,
    sort: saleFields[sort.key] || "at",
    descending: String(sort.direction === "descending"),
    limit: String(settings.overviewRows),
  });
  const overview = useResource<Overview>(
    valid && page === 0 ? "/overview?" + overviewParams : null,
    rev,
    filters.toString(),
  );
  const saleList = useResource<Sale[]>(
    valid && page === 1 ? "/sales?" + filters : null,
    rev,
  );
  const receipts = useResource<Lot[]>(
    valid && page === 2 ? "/receipts?" + period : null,
    rev,
  );
  const stock = useResource<{ stock: Lot[]; value: number }>(
    valid && page === 3 ? "/stock?end=" + end : null,
    rev,
  );
  const current = [overview, saleList, receipts, stock][page];
  const error = valid ? current?.error : "Проверьте даты периода";
  const data = overview?.data;
  const selection = useResource<Detail>(
    panel === "detail" ? "/sales/" + saleId + "?" + period : null,
    rev,
  );
  const detail = selection?.data;
  const products = useResource<{ id: number; name: string }[]>(
    panel === "sale" || panel === "receipt" ? "/products" : null,
  );
  const popup = panel === "detail" ? selection : products;
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") B("");
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  const sales = data?.sales ?? saleList?.data ?? [],
    lots = receipts?.data ?? stock?.data?.stock ?? [],
    groups = (group ? data?.by_market : data?.by_product) || [];
  function toggleSort(key: string) {
    setSorts((prev) => ({
      ...prev,
      [table]: {
        key,
        direction:
          prev[table].key === key && prev[table].direction === "descending"
            ? "ascending"
            : "descending",
      },
    }));
  }
  type Columns<T> = Record<string, (row: T) => number | string | null>;
  const saleColumns: Columns<Sale> = {
    Дата: (s) => s.at,
    Товар: (s) => s.product_name,
    Площадка: (s) => s.market,
    "Кол-во": (s) => s.qty,
    Выручка: (s) => s.revenue,
    FIFO: (s) => s.cost,
    Расходы: (s) => s.expense,
    Прибыль: (s) => s.profit,
    Маржа: (s) => s.margin,
  };
  const lotColumns: Columns<Lot> = {
    Поступление: (l) => l.at,
    Партия: (l) => l.id,
    Товар: (l) => l.product_name,
    Цена: (l) => l.price,
    [page === 2 ? "Принято" : "Остаток"]: (l) => l.qty,
    Стоимость: (l) => l.value,
  };
  function ordered<T>(rows: T[], columns: Columns<T>) {
    if (!sort) return rows;
    const value = columns[sort.key];
    const direction = sort.direction === "ascending" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const x = value(a),
        y = value(b);
      if (x === null || y === null)
        return Number(x === null) - Number(y === null);
      return (
        direction *
        (typeof x === "number" && typeof y === "number"
          ? x - y
          : String(x).localeCompare(String(y), settings.locale, {
              numeric: true,
            }))
      );
    });
  }
  const selling = panel === "sale";
  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    W(true);
    A("");
    const form = new FormData(e.currentTarget),
      d = String(form.get("day"));
    const body: any = {
      day: d,
      product: Number(form.get("product")),
      qty: Number(form.get("qty")),
      price: form.get("price"),
    };
    if (selling) {
      body.market = form.get("market");
      keys.forEach((k) => (body[k] = form.get(k) || "0"));
    }
    try {
      const res = await fetch(
        settings.apiBase + "/" + (selling ? "sales" : "receipts"),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
      );
      if (!res.ok) {
        const msg = (await res.json()).detail;
        A(typeof msg === "string" ? msg : "Проверьте значения полей");
        return;
      }
      if (d < start) S(d);
      if (d > end) E(d);
      if (selling && market !== "all") M(body.market);
      B("");
      P(selling ? 1 : 2);
      R(rev + 1);
    } catch {
      A("Не удалось сохранить операцию");
    } finally {
      W(false);
    }
  }
  return (
    <>
      <header>
        <nav>
          <strong>EXPIM</strong>
          {pages.map((n, i) => (
            <button
              key={i}
              className={page === i ? "on" : ""}
              onClick={() => P(i)}
            >
              {n}
            </button>
          ))}
          <small>Управленческий учёт</small>
        </nav>
      </header>
      <main>
        <div className="line">
          <h1>{page ? pages[page] : "Финансовый обзор"}</h1>
          <div className="filters">
            {page !== 3 && (
              <>
                <input
                  aria-label="Начало"
                  type="date"
                  value={start}
                  onChange={(e) => S(e.target.value)}
                />
                —
              </>
            )}
            <input
              aria-label="Конец"
              type="date"
              value={end}
              onChange={(e) => E(e.target.value)}
            />
            {page < 2 && (
              <select
                aria-label="Площадка"
                value={market}
                onChange={(e) => M(e.target.value)}
              >
                <option value="all">Все площадки</option>
                {markets.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            )}
            <button
              disabled={!current?.data}
              className="primary"
              onClick={() => {
                A("");
                B(page === 2 || page === 3 ? "receipt" : "sale");
              }}
            >
              ＋ Добавить
            </button>
          </div>
        </div>
        {error && <p className="neg">{error}</p>}
        {valid && !current && <p role="status">Загрузка…</p>}
        {current?.data && (
          <>
            {data && (
              <>
                <div className="metrics">
                  {[
                    [
                      "Прибыль",
                      rub(data.totals.profit),
                      "Маржа " + percent(data.margin),
                    ],
                    [
                      "Выручка",
                      rub(data.totals.revenue),
                      "Продано, шт. · " + data.sold_qty,
                    ],
                    ["Себестоимость", rub(data.totals.cost), "По методу FIFO"],
                    ["Расходы", rub(data.totals.expense), "По продажам"],
                    [
                      "В остатках",
                      rub(data.totals.stock),
                      "Весь склад на " + date(Date.parse(end)).slice(0, 5),
                    ],
                  ].map(([n, v, h]) => (
                    <div className="card" key={n}>
                      {n}
                      <b className="total">{v}</b>
                      <small>{h}</small>
                    </div>
                  ))}
                </div>
                <div className="pair">
                  <section>
                    <div className="row">
                      <h2>Прибыль</h2>
                      <div className="tabs">
                        {["По товарам", "По площадкам"].map((n, i) => (
                          <button
                            key={n}
                            className={group === i ? "on" : ""}
                            onClick={() => G(i)}
                          >
                            {n}
                          </button>
                        ))}
                      </div>
                    </div>
                    {groups.map((x) => (
                      <div className="group" key={x.name}>
                        <div className="row">
                          <span>
                            {x.name}
                            <small>Маржа {percent(x.margin)}</small>
                          </span>
                          <b className={x.profit < 0 ? "neg" : ""}>
                            {rub(x.profit)}
                          </b>
                        </div>
                        <div className="bar">
                          <div
                            style={{
                              width: x.relative_profit_pct + "%",
                              background: x.profit < 0 ? "#cb5349" : undefined,
                            }}
                          />
                        </div>
                      </div>
                    ))}
                    {!groups.length && <p>Нет продаж</p>}
                  </section>
                  <section>
                    <h2>Структура расходов</h2>
                    <div className="row breakdown">
                      <div
                        className="ring"
                        style={{
                          background: data.totals.expense
                            ? "conic-gradient(" +
                              data.expenses
                                .map(
                                  (item, i) =>
                                    colors[i] +
                                    " " +
                                    item.start_pct +
                                    "% " +
                                    item.end_pct +
                                    "%",
                                )
                                .join(",") +
                              ")"
                            : "#eee",
                        }}
                      >
                        <b>{rub(data.totals.expense)}</b>
                      </div>
                      <div className="legend">
                        {data.expenses.map(({ category: k, amount }, i) => (
                          <div className="row" key={k}>
                            <span>
                              <i style={{ background: colors[i] }} />
                              {feeNames[k] ?? k}
                            </span>
                            <b>{rub(amount)}</b>
                          </div>
                        ))}
                      </div>
                    </div>
                  </section>
                </div>
              </>
            )}
            <section>
              <div className="row">
                <h2>
                  {
                    [
                      "Продажи за период",
                      "Все продажи",
                      "Партии за период",
                      "Общий склад на " + date(Date.parse(end)),
                    ][page]
                  }
                </h2>
                {page === 0 ? (
                  <button className="link" onClick={() => P(1)}>
                    Все продажи →
                  </button>
                ) : page === 3 ? (
                  <b>{stock?.data && rub(stock.data.value)}</b>
                ) : null}
              </div>
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      {Object.keys(page < 2 ? saleColumns : lotColumns).map(
                        (n) => (
                          <th
                            key={n}
                            scope="col"
                            aria-sort={
                              sort?.key === n ? sort.direction : undefined
                            }
                          >
                            <button
                              className="sort"
                              onClick={() => toggleSort(n)}
                            >
                              {n}
                              <span aria-hidden="true">
                                {sort.key === n &&
                                sort.direction === "descending"
                                  ? "↓"
                                  : "↑"}
                              </span>
                            </button>
                          </th>
                        ),
                      )}
                      {page < 2 && <th aria-label="Действия" />}
                    </tr>
                  </thead>
                  <tbody aria-busy={overview?.pending}>
                    {page < 2
                      ? (page === 0 ? sales : ordered(sales, saleColumns)).map(
                          (s) => (
                            <tr
                              key={s.id}
                              className="click"
                              onClick={() => {
                                H(s.id);
                                B("detail");
                              }}
                            >
                              <td>{date(s.at)}</td>
                              <td>{s.product_name}</td>
                              <td>
                                <span className={"badge " + s.market}>
                                  {s.market}
                                </span>
                              </td>
                              <td>{s.qty}</td>
                              <td>{rub(s.revenue)}</td>
                              <td>{rub(s.cost)}</td>
                              <td>{rub(s.expense)}</td>
                              <td>
                                <b className={s.profit < 0 ? "neg" : "pos"}>
                                  {rub(s.profit)}
                                </b>
                              </td>
                              <td>{percent(s.margin)}</td>
                              <td>
                                <button className="link">Расчёт ›</button>
                              </td>
                            </tr>
                          ),
                        )
                      : ordered(lots, lotColumns).map((l) => (
                          <tr key={l.id}>
                            <td>{date(l.at)}</td>
                            <td>№{l.id}</td>
                            <td>{l.product_name}</td>
                            <td>{rub(l.price)}</td>
                            <td>{l.qty}</td>
                            <td>{rub(l.value)}</td>
                          </tr>
                        ))}
                  </tbody>
                </table>
                {!(page < 2 ? sales.length : lots.length) && (
                  <p>Нет данных за выбранный период</p>
                )}
              </div>
            </section>
            {panel && (
              <div className="shade" onClick={() => B("")}>
                <aside role="dialog" onClick={(e) => e.stopPropagation()}>
                  <div className="row">
                    <h2>
                      {panel === "detail"
                        ? "Продажа №" + saleId
                        : "Новая операция"}
                    </h2>
                    <button aria-label="Закрыть" onClick={() => B("")}>
                      ✕
                    </button>
                  </div>
                  {!popup ? (
                    <p role="status">Загрузка…</p>
                  ) : popup.error ? (
                    <p className="neg">{popup.error}</p>
                  ) : detail ? (
                    <>
                      <p>
                        {detail.product_name} · {detail.market} ·{" "}
                        {date(detail.at)}
                      </p>
                      <div className="row">
                        Выручка · {detail.qty} × {rub(detail.price)}
                        <b>{rub(detail.revenue)}</b>
                      </div>
                      <h3>Себестоимость по FIFO</h3>
                      {detail.fifo.map((l) => (
                        <div key={l.id} className="row">
                          №{l.id} · {date(l.at)} · {l.qty} × {rub(l.price)}
                          <b>{rub(l.value)}</b>
                        </div>
                      ))}
                      <h3>Расходы</h3>
                      {keys.map((k) => (
                        <div key={k} className="row">
                          {feeNames[k] ?? k}
                          <b>{rub(detail.fees[k] || 0)}</b>
                        </div>
                      ))}
                      <h3>Прибыль</h3>
                      {rub(detail.revenue)} − {rub(detail.cost)} −{" "}
                      {rub(detail.expense)}
                      <b className="total">{rub(detail.profit)}</b>
                    </>
                  ) : (
                    <>
                      <div className="tabs">
                        {["Продажа", "Поступление"].map((n, i) => (
                          <button
                            key={i}
                            className={selling === !i ? "on" : ""}
                            onClick={() => {
                              A("");
                              B(i ? "receipt" : "sale");
                            }}
                          >
                            {n}
                          </button>
                        ))}
                      </div>
                      <form onSubmit={save} key={panel}>
                        <label>
                          Дата
                          <input
                            required
                            type="date"
                            name="day"
                            defaultValue={end}
                          />
                        </label>
                        <label>
                          Товар
                          <select name="product">
                            {products?.data?.map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.name}
                              </option>
                            ))}
                          </select>
                        </label>
                        {selling && (
                          <label>
                            Площадка
                            <select
                              name="market"
                              defaultValue={
                                markets.includes(market) ? market : markets[0]
                              }
                            >
                              {markets.map((name) => (
                                <option key={name}>{name}</option>
                              ))}
                            </select>
                          </label>
                        )}
                        <div className="fields">
                          <label>
                            Количество
                            <input
                              required
                              name="qty"
                              type="number"
                              min="1"
                              defaultValue="1"
                            />
                          </label>
                          <label>
                            Цена за штуку, ₽
                            <input required name="price" {...moneyInput} />
                          </label>
                        </div>
                        {selling &&
                          keys.map((k) => (
                            <label key={k}>
                              {feeNames[k] ?? k}, ₽
                              <input
                                name={k}
                                {...moneyInput}
                                defaultValue="0"
                              />
                            </label>
                          ))}
                        {alert && <p className="neg">{alert}</p>}
                        <button disabled={busy} className="primary">
                          Сохранить
                        </button>
                      </form>
                    </>
                  )}
                </aside>
              </div>
            )}
          </>
        )}
      </main>
    </>
  );
}
const root = document.getElementById("root");
if (!root) throw new Error("Не найден корневой элемент приложения");
createRoot(root).render(<App />);
