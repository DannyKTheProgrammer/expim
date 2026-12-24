import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { settings } from "./settings";
const { colors, markets } = settings;
const rub = (v: number) =>
  (v / settings.kopecksPerRuble).toLocaleString(settings.locale, { maximumFractionDigits: 2 }) + " ₽";
const day = (v: number) => new Date(v).toISOString().slice(0, 10);
const date = (v: number) => day(v).split("-").reverse().join(".");
const feeNames = {
  commission: "Комиссия",
  logistics: "Логистика",
  advertising: "Реклама",
};
const keys = Object.keys(feeNames);
const margin = (p: number, r: number) =>
  r
    ? ((100 * p) / r).toLocaleString(settings.locale, { maximumFractionDigits: 2 }) +
      " %"
    : "—";
type Lot = {
  id: number;
  product_id: number;
  qty: number;
  price: number;
  at: number;
  remaining: number;
};
type Sale = Lot & {
  market: string;
  profit: number;
  revenue: number;
  expense: number;
  cost: number;
  fees: Record<string, number>;
  fifo: Lot[];
};
type Data = {
  products: { id: number; name: string }[];
  sales: Sale[];
  lots: Lot[];
  totals: Record<string, number>;
};
const pages = ["Обзор", "Продажи", "Поступления", "Остатки"];
function App() {
  const [page, P] = useState(0),
    [start, S] = useState(settings.start),
    [end, E] = useState(settings.end),
    [market, M] = useState("all");
  const [data, D] = useState<Data>(),
    [group, G] = useState(0),
    [panel, B] = useState(""),
    [detail, H] = useState<Sale>(),
    [error, X] = useState(""),
    [alert, A] = useState(""),
    [rev, R] = useState(0),
    [busy, W] = useState(false);
  useEffect(() => {
    let active = true;
    X("");
    D(undefined);
    if (!start || !end || end < start) {
      X("Проверьте даты периода");
      return;
    }
    fetch(settings.apiBase + "/dashboard?" + new URLSearchParams({ start, end, market }))
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((x) => active && D(x))
      .catch(() => active && X("Ошибка загрузки данных"));
    return () => {
      active = false;
    };
  }, [start, end, market, rev]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") B("");
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  const sales = data?.sales || [],
    lots = data?.lots || [],
    t = data?.totals;
  const product = (id: number) => data.products.find((p) => p.id === id).name;
  type Sort = { key: string; direction: "ascending" | "descending" };
  const [sorts, setSorts] = useState<Record<number, Sort>>({});
  const table = page < 2 ? 0 : page;
  const sort = sorts[table];
  function toggleSort(key: string) {
    setSorts((prev) => ({
      ...prev,
      [table]: {
        key,
        direction:
          prev[table]?.key === key && prev[table].direction === "ascending"
            ? "descending"
            : "ascending",
      },
    }));
  }
  type Columns<T> = Record<string, (row: T) => number | string | null>;
  const saleColumns: Columns<Sale> = {
    Дата: (s) => s.at,
    Товар: (s) => product(s.product_id),
    Площадка: (s) => s.market,
    "Кол-во": (s) => s.qty,
    Выручка: (s) => s.revenue,
    FIFO: (s) => s.cost,
    Расходы: (s) => s.expense,
    Прибыль: (s) => s.profit,
    Маржа: (s) => (s.revenue ? s.profit / s.revenue : null),
  };
  const quantity = (l: Lot) => (page === 2 ? l.qty : l.remaining);
  const lotColumns: Columns<Lot> = {
    Поступление: (l) => l.at,
    Партия: (l) => l.id,
    Товар: (l) => product(l.product_id),
    Цена: (l) => l.price,
    [page === 2 ? "Принято" : "Остаток"]: quantity,
    Стоимость: (l) => quantity(l) * l.price,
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
          : String(x).localeCompare(String(y), settings.locale, { numeric: true }))
      );
    });
  }
  const groups = [
    ...new Set(sales.map((s) => (group ? s.market : product(s.product_id)))),
  ]
    .map((name) => {
      const rows = sales.filter(
        (s) => (group ? s.market : product(s.product_id)) === name,
      );
      return {
        name,
        p: rows.reduce((a, b) => a + b.profit, 0),
        r: rows.reduce((a, b) => a + b.revenue, 0),
      };
    })
    .sort((a, b) => b.p - a.p);
  const fees = keys.map((k) => sales.reduce((a, s) => a + (s.fees[k] || 0), 0));
  const angle = (n: number) => (t?.expense ? (n / t.expense) * 360 : 0);
  const f = angle(fees[0]),
    g = angle(fees[0] + fees[1]);
  const selling = panel === "sale";
  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    W(true);
    A("");
    const form = new FormData(e.currentTarget),
      d = String(form.get("day"));
    const amount = (k: string) => Math.round(Number(form.get(k)) * settings.kopecksPerRuble);
    const body: any = {
      day: d,
      product: Number(form.get("product")),
      qty: Number(form.get("qty")),
      price: amount("price"),
    };
    if (selling) {
      body.market = form.get("market");
      keys.forEach((k) => (body[k] = amount(k)));
    }
    try {
      const res = await fetch(settings.apiBase + "/" + (selling ? "sales" : "receipts"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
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
            <input
              aria-label="Начало"
              type="date"
              value={start}
              onChange={(e) => S(e.target.value)}
            />{" "}
            —{" "}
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
                {markets.map((name) => <option key={name}>{name}</option>)}
              </select>
            )}
            <button
              disabled={!data}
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
        {data && (
          <>
            {!page && (
              <>
                <div className="metrics">
                  {[
                    [
                      "Прибыль",
                      rub(t.profit),
                      "Маржа " + margin(t.profit, t.revenue),
                    ],
                    [
                      "Выручка",
                      rub(t.revenue),
                      "Продано, шт. · " + sales.reduce((a, s) => a + s.qty, 0),
                    ],
                    ["Себестоимость", rub(t.cost), "По методу FIFO"],
                    ["Расходы", rub(t.expense), "По продажам"],
                    [
                      "В остатках",
                      rub(t.stock),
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
                            <small>Маржа {margin(x.p, x.r)}</small>
                          </span>
                          <b className={x.p < 0 ? "neg" : ""}>{rub(x.p)}</b>
                        </div>
                        <div className="bar">
                          <div
                            style={{
                              width:
                                (100 * Math.abs(x.p)) /
                                  Math.max(
                                    1,
                                    ...groups.map((y) => Math.abs(y.p)),
                                  ) +
                                "%",
                              background: x.p < 0 ? "#cb5349" : undefined,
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
                          background: t.expense
                            ? "conic-gradient(#128775 0deg " +
                              f +
                              "deg,#84c9b0 " +
                              f +
                              "deg " +
                              g +
                              "deg,#efb555 " +
                              g +
                              "deg 360deg)"
                            : "#eee",
                        }}
                      >
                        <b>{rub(t.expense)}</b>
                      </div>
                      <div className="legend">
                        {keys.map((k, i) => (
                          <div className="row" key={k}>
                            <span>
                              <i style={{ background: colors[i] }} />
                              {feeNames[k]}
                            </span>
                            <b>{rub(fees[i])}</b>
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
                  <b>{rub(t.stock)}</b>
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
                                {sort?.key === n
                                  ? sort.direction === "ascending"
                                    ? "↑"
                                    : "↓"
                                  : "↕"}
                              </span>
                            </button>
                          </th>
                        ),
                      )}
                      {page < 2 && <th aria-label="Действия" />}
                    </tr>
                  </thead>
                  <tbody>
                    {page < 2
                      ? ordered(sales, saleColumns)
                          .slice(0, page ? undefined : settings.overviewRows)
                          .map((s) => (
                            <tr
                              key={s.id}
                              className="click"
                              onClick={() => {
                                H(s);
                                B("detail");
                              }}
                            >
                              <td>{date(s.at)}</td>
                              <td>{product(s.product_id)}</td>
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
                              <td>{margin(s.profit, s.revenue)}</td>
                              <td>
                                <button className="link">Расчёт ›</button>
                              </td>
                            </tr>
                          ))
                      : ordered(lots, lotColumns)
                          .filter((l) =>
                            page === 2 ? day(l.at) >= start : l.remaining > 0,
                          )
                          .map((l) => (
                            <tr key={l.id}>
                              <td>{date(l.at)}</td>
                              <td>№{l.id}</td>
                              <td>{product(l.product_id)}</td>
                              <td>{rub(l.price)}</td>
                              <td>{page === 2 ? l.qty : l.remaining}</td>
                              <td>
                                {rub(
                                  (page === 2 ? l.qty : l.remaining) * l.price,
                                )}
                              </td>
                            </tr>
                          ))}
                  </tbody>
                </table>
                {!(page < 2
                  ? sales.length
                  : lots.some((l) =>
                      page === 2 ? day(l.at) >= start : l.remaining > 0,
                    )) && <p>Нет данных за выбранный период</p>}
              </div>
            </section>
            {panel && (
              <div className="shade" onClick={() => B("")}>
                <aside role="dialog" onClick={(e) => e.stopPropagation()}>
                  <div className="row">
                    <h2>
                      {panel === "detail"
                        ? "Продажа №" + detail.id
                        : "Новая операция"}
                    </h2>
                    <button aria-label="Закрыть" onClick={() => B("")}>
                      ✕
                    </button>
                  </div>
                  {panel === "detail" ? (
                    <>
                      <p>
                        {product(detail.product_id)} · {detail.market} ·{" "}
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
                          <b>{rub(l.qty * l.price)}</b>
                        </div>
                      ))}
                      <h3>Расходы</h3>
                      {keys.map((k) => (
                        <div key={k} className="row">
                          {feeNames[k]}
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
                            {data.products.map((p) => (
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
                              defaultValue={markets.includes(market) ? market : markets[0]}
                            >
                              {markets.map((name) => <option key={name}>{name}</option>)}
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
                            <input
                              required
                              name="price"
                              type="number"
                              min="0"
                              step=".01"
                            />
                          </label>
                        </div>
                        {selling &&
                          keys.map((k) => (
                            <label key={k}>
                              {feeNames[k]}, ₽
                              <input
                                name={k}
                                type="number"
                                min="0"
                                step=".01"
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
createRoot(document.getElementById("root")).render(<App />);
