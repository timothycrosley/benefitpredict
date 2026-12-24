export interface CountyQuery {
  state: string;
  county: string;
  year: 2026 | 2027;
  code: string;
  zip?: string;
}
export interface Offering {
  id: string;
  name: string;
  carrier: string;
  network: string | null;
  evidence: string | null;
  premiums_cents: (number | null)[] | null;
  benefits: unknown;
  details: Record<string, unknown>;
}
export interface Price {
  network: string;
  provider_id: number;
  provider: string;
  city: string;
  basis: string;
  role: string;
  modifier: string | null;
  cents: number[];
  snapshot: string | null;
  scope: string | null;
  sources: unknown;
  evidence: string | null;
  coverage?: string;
}
export interface CountyMarket extends Omit<CountyQuery, 'zip'> {
  version: 1;
  revision: string;
  plans: Offering[];
  prices: Price[];
}
export function countyData(query: CountyQuery, get?: typeof fetch): Promise<CountyMarket>;
export function marketInfo(state: string, get?: typeof fetch): Promise<{
  state: string;
  revision: string;
  years: number[];
  counties: Record<string, string>;
  codes: string[];
}>;
