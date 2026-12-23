export function formatPrice(value: number | null, currency: string): string {
  if (value === null) return "-";
  try {
    // Intl picks the right fraction digits per currency (0 for JPY/KRW,
    // 3 for KWD/BHD), so we never render "JPY 1200.00".
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
    }).format(value);
  } catch {
    return `${currency} ${value.toFixed(2)}`;
  }
}
