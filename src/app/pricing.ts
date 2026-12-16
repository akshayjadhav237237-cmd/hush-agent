/**
 * Optional price per million tokens, entered by the person and kept only in this browser.
 * Hush ships no built-in prices: they change, and an invented number would look like a fact.
 */
const KEY = 'hush.pricing';

export interface Pricing {
  input: string;
  output: string;
}

export function loadPricing(): Pricing {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? '{}') as Partial<Pricing>;
    return { input: typeof raw.input === 'string' ? raw.input : '', output: typeof raw.output === 'string' ? raw.output : '' };
  } catch {
    return { input: '', output: '' };
  }
}

export function savePricing(p: Pricing): void {
  try {
    localStorage.setItem(KEY, JSON.stringify({ input: p.input.slice(0, 12), output: p.output.slice(0, 12) }));
  } catch {
    /* storage may be blocked; the numbers just will not be remembered */
  }
}

const parsePrice = (text: string): number | null => {
  const n = Number(text.trim());
  return text.trim() !== '' && Number.isFinite(n) && n >= 0 ? n : null;
};

/** Cost in US dollars, or null until both prices are filled in. */
export function estimateCost(tokensIn: number, tokensOut: number, p: Pricing): number | null {
  const pin = parsePrice(p.input);
  const pout = parsePrice(p.output);
  if (pin === null || pout === null) return null;
  return (tokensIn / 1_000_000) * pin + (tokensOut / 1_000_000) * pout;
}
