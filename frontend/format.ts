import { settings } from "./settings";

// Отображение значений отчёта.
const decimal = new Intl.NumberFormat(settings.locale, {
  maximumFractionDigits: 2,
});
export const rub = (kopecks: number) =>
  decimal.format(kopecks / settings.kopecksPerRuble) + " ₽";
export const percent = (value: number | null) =>
  value === null ? "—" : decimal.format(value) + " %";
export const date = (timestamp: number) =>
  new Date(timestamp).toISOString().slice(0, 10).split("-").reverse().join(".");
