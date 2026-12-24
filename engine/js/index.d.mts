export type Metadata = Record<string, unknown>;
export type Year = 2026 | 2027;
export type WasmSource = URL | string | WebAssembly.Module | ArrayBuffer | Uint8Array;
export interface Location { county: string; year: Year; zip?: string }
export interface Household {
  ages: readonly number[];
  /** Annual dollars. Omit or pass null to request gross premiums. */
  income?: number | null;
  size?: number;
  months?: number;
  noFederal?: boolean;
  employer?: boolean;
  medicareClear?: boolean;
  pregnancies?: readonly { age: number; ended?: boolean }[];
  prior?: readonly { paidCents?: number; deductibleCents?: number; rxDeductibleCents?: number; rxPaidCents?: number }[];
}
export interface CareEvent {
  service: string;
  count?: number;
  days?: number;
  member?: number;
  code?: string;
  allowedCents?: number;
  /** Confirmed covered Washington insulin, one fill per occurrence with an explicit pharmacy tier. */
  insulin?: boolean;
  uncovered?: boolean;
  cashCents?: number;
  facilityCents?: number;
  provenance?: Metadata;
}
export type Care = readonly CareEvent[] | Readonly<Record<string, number>>;
export interface Comparison extends Location, Household { care?: Care }
export interface Simulation extends Location {
  care?: Care;
  households: Iterable<Household>;
  batchSize?: number;
}
export interface Issue { code: string; message: string }
export interface Payment {
  deductible_cents: number;
  deductible_credit_cents: number;
  copay_cents: number;
  coinsurance_cents: number;
  plan_pays_cents: number;
  limited: boolean;
}
export interface ClaimLine {
  event: number;
  occurrence: number;
  member: number;
  service: string;
  code: string | null;
  rule: unknown;
  allowed_cents: number;
  provenance: Metadata | null;
  payment?: Payment;
  uncovered?: boolean;
  estimated_rule?: boolean;
  hospital?: { treatment: string; base_cents: number; facility_cents: number };
  owe_cents: number;
  member_remaining: Metadata;
  family_remaining?: Metadata;
}
export interface Quote {
  id: string;
  name: string;
  carrier: string;
  metal: string;
  network: string | null;
  year: Year;
  state: string;
  county: string;
  revision: string;
  policy_version: string;
  evidence: string | null;
  estimated_limits: boolean;
  status: 'complete' | 'incomplete';
  issues: Issue[];
  gross_monthly_cents: number | null;
  monthly_premium_cents: number | null;
  subsidy_cents: number | null;
  premiums_cents: number | null;
  care_cents: number | null;
  annual_cost_cents: number | null;
  worst_case_cents: number | null;
  breakdown: ClaimLine[];
  assistance: Metadata;
  provenance: Metadata;
}
export interface Plan {
  id: string;
  name: string;
  carrier: string;
  metal: string;
  premiums_cents: (number | null)[] | null;
  benefits: Metadata | null;
  details: Metadata;
  network: string | null;
  evidence: string | null;
  zips: string[] | null;
  standard: boolean | null;
  provenance?: Metadata;
  prices?: Record<string, { allowed_cents: number; provenance: Metadata }>;
}
export interface LocalPlans {
  state: string;
  county: string;
  year: Year;
  revision: string;
  plans: Plan[];
}
export interface WashingtonYear { plans: Metadata[]; designs: Record<string, Metadata> }
export type WashingtonBook = Partial<Record<Year, WashingtonYear>>;
export interface NationalCatalog {
  state: string;
  base_year: Year;
  counties: Record<string, [string, string | Record<string,string>, string]>;
  catalogs: Record<string, { year: Year; plans: Metadata[]; areas?: string | Record<string,string> }>;
}
export interface Link {
  year: Year;
  county: string;
  catalog: string;
  ordinal: number;
  plan_id: string;
  network: string | null;
  evidence: string | null;
}
export interface WashingtonMarket { state: 'WA'; revision: string; books: Record<string, WashingtonBook>; services?: Record<string, Metadata[]> }
export interface NationalMarket { state: string; revision: string; book: NationalCatalog; links: Link[] }
export type Market = WashingtonMarket | NationalMarket;
export interface DownloadOptions { county?: string; signal?: AbortSignal; fetch?: typeof fetch }
export interface LoadOptions extends DownloadOptions { market?: Market; wasm?: WasmSource }

export function downloadMarket(state: string, options?: DownloadOptions): Promise<Market>;
export function fromWashington(input: { county: string; book: WashingtonBook; revision: string; services?: Metadata[] }): WashingtonMarket;
export function fromNational(input: { book: NationalCatalog; revision: string; links?: Link[] }): NationalMarket;
export function localPlans(market: Market, location: Location): LocalPlans;
export class EngineError extends Error {
  constructor(code: string, message: string, options?: ErrorOptions);
  readonly code: string;
}
export interface WireHousehold {
  ages: readonly number[];
  income_cents?: number | null;
  size?: number;
  months?: number;
  zip_code?: string;
  no_federal?: boolean;
  employer?: boolean;
  medicare_clear?: boolean;
  pregnancies?: readonly { age: number; ended?: boolean }[];
  prior?: readonly { paid_cents?: number; deductible_cents?: number; rx_deductible_cents?: number; rx_paid_cents?: number }[];
}
export interface WireEvent extends Omit<CareEvent,'allowedCents'> { allowed_cents?: number }
export interface Ranking extends LocalPlans { household: WireHousehold; care?: readonly WireEvent[] }
export interface Operations {
  rank_plans: [Ranking, Quote[]];
  estimate: [Ranking & { plan_id: string }, Quote];
  simulate: [Omit<Ranking,'household'> & { households: readonly WireHousehold[] }, Quote[][]];
  premium_for: [{ premiums_cents: readonly (number | null)[]; ages: readonly number[]; tier?: number }, { monthly_cents: number }];
  annual_total: [{ monthly_cents: number; care_cents: number; months: number }, { total_cents: number }];
  cost_share: [{
    allowed_cents: number; remaining_cents: number; room_cents: number; deductible: boolean;
    copay_cents?: number; coinsurance?: number; days?: number;
  }, {
    deductible_cents: number; copay_cents: number; coinsurance_cents: number;
    owe_cents: number; plan_pays_cents: number; limited: boolean;
  }];
}
export type Request<K extends keyof Operations> = { schema_version: 1; operation: K; input: Operations[K][0] };
export type Response<T> = { schema_version: 1; engine_version: string } &
  ({ result: T; error?: never } | { result?: never; error: Issue });
export interface Engine {
  execute<K extends keyof Operations>(request: Request<K>): Response<Operations[K][1]>;
  execute(request: unknown): Response<unknown>;
  run<K extends keyof Operations>(operation: K, input: Operations[K][0]): Operations[K][1];
}
export function createEngine(source?: WasmSource): Promise<Engine>;
export class BenefitPredict {
  constructor(engine: Engine, market: Market);
  static load(state: string, options?: LoadOptions): Promise<BenefitPredict>;
  readonly state: string;
  readonly revision: string;
  snapshot(): Market;
  rankPlans(options: Comparison): Quote[];
  estimate(options: Comparison & {planId: string}): Quote;
  simulate(options: Simulation): Quote[][];
  batches(options: Simulation): Generator<Quote[][], void, unknown>;
}
