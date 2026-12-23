/** The stored prices can lag behind Apple, which decides on apply, so their count is dated. */
export function freeTrialQuestion(
  length: string,
  storedPrices: number | undefined,
  mayHaveOffers: boolean,
): string {
  const count = storedPrices ? ` (${storedPrices} at the last price sync)` : "";
  const question = `Give new subscribers a free trial of ${length} in every territory that has a price${count}?`;
  if (!mayHaveOffers) return question;
  return `${question} Existing offers are replaced unless they already match, and offers in territories without a price are removed. Offers that cannot be replaced safely stay unchanged.`;
}
