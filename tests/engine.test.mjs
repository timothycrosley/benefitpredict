import { WA_DATA, WA_DATA_URL, waDataPath, waDataUrl } from "./wa-data-root.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { evidence, matches } from "../site/wa/king/insights.js";
import * as E from "../site/wa/king/engine.js";

const load = (name) => JSON.parse(readFileSync(new URL(`king/data/${name}.json`, WA_DATA_URL)));
const { 2026: book26, 2027: book } = load("plans");
const { services, drugs, facility } = load("services");
const { silver, bronze, complete, vital, silver87 } = book.designs;
const item = (id) => [...services, ...drugs].find((s) => s.id === id);

test("copay before the deductible", () => {
  const year = E.newYear(silver);
  const c = E.claim(silver, year, "specialist", 231);
  assert.deepEqual([c.owe, c.copay, c.planPays, c.why], [65, 65, 166, "copay"]);
  assert.deepEqual([year.deductible, year.oop], [0, 65]);
});

test("two $1 visits, then the regular copay; therapy has its own two", () => {
  const year = E.newYear(silver);
  assert.deepEqual([1, 2, 3].map(() => E.claim(silver, year, "pcp", 110).owe), [1, 1, 20]);
  assert.equal(E.claim(silver, year, "mental", 110).owe, 1);
  assert.equal(E.claim(silver, year, "chiro", 40).owe, 20);
});

test("a copay never exceeds the price", () => {
  assert.equal(E.claim(silver, E.newYear(silver), "lab", 12.5).owe, 12.5);
});

test("deductible, then coinsurance, within one claim", () => {
  const c = E.claim(bronze, E.newYear(bronze, { paid: 6900 }), "imaging", 400);
  assert.deepEqual([c.deductible, c.coinsurance, c.owe, c.why], [100, 120, 220, "split"]);
});

test("copay after deductible", () => {
  assert.equal(E.claim(silver, E.newYear(silver), "er", 950).owe, 950);
  assert.equal(E.claim(silver, E.newYear(silver, { paid: 2800 }), "er", 950).owe, 800);
});

test("the out-of-pocket limit stops the bill", () => {
  const year = E.newYear(bronze, { paid: 11790 });
  const c = E.claim(bronze, year, "imaging", 400);
  assert.deepEqual([c.owe, c.why, year.oop], [10, "limit", 11800]);
  assert.equal(E.claim(bronze, year, "imaging", 400).owe, 0);
});

test("preventive care is free and insulin is capped at $35", () => {
  assert.equal(E.visit(bronze, E.newYear(bronze), item("mammo"), 240)[0].owe, 0);
  assert.equal(E.visit(bronze, E.newYear(bronze), item("rx_lantus"), 71)[0].owe, 28.4);
  assert.equal(E.visit(silver, E.newYear(silver), item("rx_lantus"), 71)[0].owe, 35);
});

test("a birth bills the doctor and two hospital days", () => {
  const [doctor, hospital] = E.visit(complete, E.newYear(complete), item("birth"), 3012, 13720);
  assert.deepEqual([doctor.owe, hospital.owe], [15, 1050]);
  // Vital Gold: $2,200 deductible, then $650 a day for two days.
  assert.equal(E.visit(vital, E.newYear(vital), item("birth"), 3012, 13720)[1].owe, 3500);
});

test("a separate drug deductible does not touch the medical one", () => {
  const d = book.designs["62650WA0020017"];
  const year = E.newYear(d);
  assert.equal(E.claim(d, year, "rx2", 350).deductible, 350);
  assert.deepEqual([year.rxDeductible, year.deductible], [350, 0]);
});

test("every claim adds up, for every plan and service", () => {
  for (const [key, design] of Object.entries(book.designs)) {
    for (const s of [...services, ...drugs]) {
      for (const deductible of [0, design.deductible / 2, design.deductible]) {
        const year = E.newYear(design, { paid: deductible });
        for (const c of E.visit(design, year, s, E.priceFor(s, "premera"), s.facility ? facility[s.facility].typical : 0)) {
          assert.ok(Math.abs(c.deductible + c.copay + c.coinsurance - c.owe) < 0.02, `${key} ${s.id}`);
          assert.ok(c.owe >= 0 && c.planPays >= -0.01 && year.oop <= design.oop_max + 0.01, `${key} ${s.id}`);
        }
      }
    }
  }
});

test("52 King County exchange plans, each with benefits", () => {
  assert.equal(book.plans.length, 52);
  for (const p of book.plans) assert.ok(book.designs[p.design], p.id);
});

test("premiums match the state filings", () => {
  const plan = (id) => book.plans.find((p) => p.id === id);
  assert.equal(E.fullPremium(plan("49831WA1940001"), [40]), 1167.55);
  assert.equal(E.fullPremium(plan("18581WA0140003"), [40]), 468.66);
  const p = plan("18581WA0140003");
  assert.equal(E.fullPremium(p, [40, 1, 2, 3, 4]), E.fullPremium(p, [40, 1, 2, 3]), "a fourth child is free");
});

test("premium help follows the 2027 IRS table", () => {
  assert.ok(Math.abs(E.expectedShare(300) - 0.1022) < 1e-9);
  assert.ok(Math.abs(E.expectedShare(400) - 0.1022) < 1e-9);
  assert.equal(E.expectedShare(401), null);
  assert.ok(Math.abs(E.expectedShare(175) - 0.0554) < 1e-9);
  // One 40-year-old at 250% FPL: second-lowest Silver (Ambetter Cascade Select, $757.44) minus 8.66% of income.
  const help = E.financialHelp(book.plans, { ages: [40], income: 39900, size: 1 });
  assert.equal(help.credit, 469.5);
  assert.deepEqual([help.csr, help.stateAid], ["73", 20]);
  assert.equal(E.financialHelp(book.plans, { ages: [40], income: 64000, size: 1 }).credit, 0);
  assert.equal(E.financialHelp(book.plans, { ages: [40], income: 20000, size: 1 }).medicaid, true);
});

test("income unlocks better Silver cost sharing", () => {
  const plan = book.plans.find((p) => p.id === "61836WA0050037");
  assert.equal(E.designFor(plan, book.designs, "87"), silver87);
  assert.equal(E.designFor(plan, book.designs, null), silver);
});

test("catastrophic plans are hidden from people 30 and over", () => {
  const rank = (age) => E.rankPlans(book, [], { ages: [age], income: null, size: 1 }).rows;
  assert.equal(rank(40).length, 51);
  assert.equal(rank(26).length, 52);
});

test("ranking is by premium plus care", () => {
  const care = [{ item: item("pcp"), qty: 3 }, { item: item("mri_knee"), qty: 1 }, { item: item("rx_eliquis"), qty: 12 }];
  const { rows } = E.rankPlans(book, care, { ages: [40], income: null, size: 1 }, { fees: facility });
  for (let i = 1; i < rows.length; i++) assert.ok(rows[i].total >= rows[i - 1].total);
  for (const r of rows) {
    assert.ok(Math.abs(r.total - r.premium - r.care) < 0.02);
    assert.ok(r.premium <= r.best && r.best <= r.total && r.total <= r.worst + 0.01, r.plan.id);
  }
});

test("2026 plans, including ones no longer sold", () => {
  assert.equal(book26.plans.length, 63);
  for (const p of book26.plans) assert.ok(book26.designs[p.design], p.id);
  assert.ok(!book.plans.some((p) => p.carrier === "lifewise"), "LifeWise left King County for 2027");
});

test("LifeWise Cascade Complete Gold 2026, late in the year", () => {
  const plan = book26.plans.find((p) => p.id === "38498WA0320010");
  const design = E.designFor(plan, book26.designs, null);
  assert.deepEqual([design.deductible, design.oop_max], [1000, 7000]);
  const owe = (start, row, price) => E.claim(design, E.newYear(design, start), row, price).owe;
  assert.equal(owe({}, "imaging", 400), 400);
  assert.equal(owe({ paid: 1000 }, "imaging", 400), 300);
  assert.equal(owe({ paid: 1000 }, "dme", 261.55), 52.31);
  assert.equal(owe({ paid: 1000 }, "lab", 28), 20);
  assert.equal(owe({ paid: 6990 }, "specialist", 167), 10);
  assert.equal(owe({ paid: 7000 }, "dme", 261.55), 0);
  // Copays can count toward the limit only, so a lower deductible amount can be given.
  assert.equal(owe({ paid: 2400, deductible: 400 }, "imaging", 400), 400);
});

test("Cascade Care Savings apply only to eligible Cascade Silver and Gold plans", () => {
  const eligible = book.plans.filter((p) => p.state_aid);
  for (const p of eligible) assert.ok(p.standard && ["Silver", "Gold"].includes(p.metal) && p.carrier !== "wellpoint", p.id);
  assert.equal(eligible.length, 27); // 6 from Ambetter, 3 from each of the other seven
  const household = { ages: [40], income: 28000, size: 1 }; // 175% of the poverty line
  const { help, rows } = E.rankPlans(book, [], household);
  assert.equal(help.stateAid, 35);
  for (const r of rows) {
    assert.ok(Math.abs(r.savings.full - r.savings.credit - r.savings.state - r.monthly) < 0.02, r.plan.id);
    const left = r.savings.full - r.savings.credit;
    assert.ok(Math.abs(r.savings.state - (r.plan.state_aid ? Math.min(35, left) : 0)) < 0.02, r.plan.id);
  }
});

test("no Cascade Care Savings above 250% of the poverty line", () => {
  const aid = (income) => E.financialHelp(book.plans, { ages: [40], income, size: 1 }).stateAid;
  assert.deepEqual([31900, 32000, 39900, 40000].map(aid), [35, 20, 20, 0]);
});

test("children are covered by Apple Health for Kids at lower incomes", () => {
  const family = (income) => E.financialHelp(book.plans, { ages: [40, 38, 6], income, size: 3 });
  const low = family(60000); // 220%
  assert.deepEqual([low.kids, low.ages, low.stateAid], [1, [40, 38], 40]);
  assert.deepEqual([family(95000).kids, family(95000).ages.length], [0, 3]); // 348%
});

test("without federal credits, state savings also reach Cascade Bronze", () => {
  const household = { ages: [40], income: 30000, size: 1, noFederal: true };
  const { help, rows } = E.rankPlans(book, [], household);
  assert.deepEqual([help.credit, help.csr, help.stateAid], [0, null, 185]);
  const row = (id) => rows.find((r) => r.plan.id === id);
  assert.deepEqual([row("87718WA2170015").savings.state, row("87718WA2170015").monthly], [185, 384.81]); // Regence Cascade Bronze
  assert.equal(row("87718WA2170028").savings.state, 0, "Regence Bronze Basic 10K isn't a Cascade plan");
  for (const r of rows) assert.equal(r.savings.state > 0, r.plan.standard && r.plan.carrier !== "wellpoint", r.plan.id);
  // With federal credits, the same Bronze plan gets none.
  const usual = E.rankPlans(book, [], { ...household, noFederal: false }).rows.find((r) => r.plan.id === "87718WA2170015");
  assert.equal(usual.savings.state, 0);
  assert.equal(E.financialHelp(book.plans, { ...household, income: 41000 }).stateAid, 0);
});

test("one amount paid fills the deductible and the limit; past the limit, every plan is free", () => {
  for (const { plans, designs } of [book26, book]) {
    for (const plan of plans) {
      const design = designs[plan.design];
      const part = E.newYear(design, { paid: design.deductible / 2 });
      assert.deepEqual([part.deductible, part.oop], [design.deductible / 2, design.deductible / 2], plan.id);
      for (const start of [{ paid: design.oop_max }, { paid: design.oop_max + 5000 }, { deductible: design.oop_max + 5000 }]) {
        for (const s of [...services, ...drugs]) {
          const claims = E.visit(design, E.newYear(design, start), s, 500, s.facility ? 5000 : 0);
          assert.equal(E.sum(claims, "owe"), 0, `${plan.id} ${s.id}`);
        }
      }
    }
  }
});

test("hospital facility fees: LifeWise ultrasound and MRI after the deductible", () => {
  const design = book26.designs.complete;
  const at = (id, price, hospital) => E.visit(design, E.newYear(design, { paid: 1000 }), item(id), price, 0, hospital).map((c) => c.owe);
  assert.deepEqual(at("us_abd", 160, 0), [30]);
  assert.deepEqual(at("us_abd", 160, 500), [30, 350]); // $30 scan plus the $350 facility copay
  assert.deepEqual(at("mri_knee", 411, 618), [300, 350]);
  assert.deepEqual(E.visit(design, E.newYear(design, { paid: 7000 }), item("us_abd"), 160, 0, 500).map((c) => c.owe), [0, 0]);
});

test("plans with their own hospital price use it instead of a second fee", () => {
  const design = book.designs["62650WA0020017"];
  const claims = E.visit(design, E.newYear(design), item("mri_knee"), 221, 0, 618);
  assert.deepEqual(claims.map((c) => c.owe), [600]);
});

test("scans and procedures carry a hospital price; free preventive care doesn't", () => {
  for (const id of ["us_abd", "mri_knee", "xray_chest", "biopsy", "echo"]) assert.ok(item(id).hospital.typical > 50, id);
  for (const id of ["mammo", "colonoscopy", "pcp", "birth"]) assert.equal(item(id).hospital, undefined, id);
});

test("recently pregnant adults get Apple Health, without counting a born baby twice", () => {
  const help = (over) => E.financialHelp(book.plans, { ages: [34, 33], income: 55000, size: 2, pregnantAge: 33, pregnancyEnded: true, ...over });
  assert.equal(help({}).pregnant, false, "baby not counted yet");
  const counted = help({ size: 3 });
  assert.deepEqual([counted.pregnant, counted.ages], [true, [34]]);
  assert.equal(help({ size: 3, income: 60000 }).pregnant, false);
});

test("pregnant adults get Apple Health up to 215%, counting the baby", () => {
  const help = (over) => E.financialHelp(book.plans, { ages: [34, 33], income: 55000, size: 2, pregnantAge: 33, ...over });
  // $55,000 is 254% for two people but 201% with the baby counted.
  const yes = help();
  assert.deepEqual([yes.pregnant, yes.ages], [true, [34]]);
  assert.equal(help({ pregnantAge: null }).pregnant, false);
  assert.equal(help({ income: 60000 }).pregnant, false); // 220%
  assert.equal(help({ noFederal: true }).pregnant, true, "immigration status doesn't matter");
  const alone = E.financialHelp(book.plans, { ages: [33], income: 30000, size: 1, pregnantAge: 33 });
  assert.deepEqual([alone.pregnant, alone.nobodyLeft, alone.ages, alone.credit], [true, true, [33], 0]);
  assert.ok(E.rankPlans(book, [], { ages: [33], income: 30000, size: 1, pregnantAge: 33 }).rows.length > 40, "still shows plans");
});

test("an everyday generic assumes coverage without a formulary warning or a verified match", () => {
  for (const year of [book26, book]) for (const plan of year.plans) {
    const generic = item("rx_generic");
    const design = year.designs[plan.design];
    const run = E.simulate(plan, design, [{item:generic, qty:12}], {denied:true});
    const row = {plan, design, run, kept:[], missing:0, stores:[], listedCount:0};
    assert.deepEqual(evidence(row).risk, []);
    assert.deepEqual(matches(row), {count:0, total:0});
    assert.equal(run.lines[0].item.benefit, "rx1");
    assert.ok(!run.lines[0].item.uncovered);
    const unknown = E.asListed(plan, {id:"unknown", group:"rx", benefit:"rx1"});
    assert.equal(unknown.found.risk, true);
  }
});

test("an everyday generic uses the plan's copay, or a typical price without one", () => {
  const owe = (design) => E.visit(design, E.newYear(design), item("rx_generic"), item("rx_generic").price)[0].owe;
  assert.equal(owe(bronze), 32);
  assert.equal(owe(silver), 25);
  assert.equal(owe(complete), 10);
  assert.equal(owe(book.designs["87718WA2170028"]), item("rx_generic").price); // Bronze Basic 10K: full price until the deductible
  assert.ok(item("rx_generic").price > 8 && item("rx_generic").price < 25);
});

test("video visits swap in only where the plan's documents support it", () => {
  const plan = (id, b = book) => b.plans.find((p) => p.id === id);
  const year = (id, care, video) => {
    const p = plan(id);
    return E.simulate(p, book.designs[p.design], care.map(([i, qty]) => ({ item: item(i), qty })), { fees: facility, video });
  };
  const essential = "87718WA2170004";
  const cascade = "87718WA2170015";
  // Regence Bronze Essential: free video therapy instead of full price until a $9,000 deductible.
  assert.ok(year(essential, [["therapy", 45]], false).owe > 4000);
  assert.equal(year(essential, [["therapy", 45]], true).owe, 0);
  assert.equal(year(essential, [["couples", 3]], true).owe, 0);
  for (const id of ["specialist", "specialist_new"]) {
    assert.equal(E.byVideo(plan(essential), item(id), true).video, undefined);
    assert.equal(year(essential, [[id, 1]], true).owe, year(essential, [[id, 1]], false).owe);
  }
  // Its policy covers video with any in-network provider; Ambetter's is its own service only.
  assert.equal(plan(essential).virtual.any_provider, true);
  assert.equal(plan("61836WA0050036").virtual.any_provider, undefined);
  // Regence Cascade Bronze: therapy is $1 twice, then $45, in person or by video. Primary care is $40 by video.
  assert.equal(year(cascade, [["therapy", 45]], true).owe, 2 + 43 * 45);
  assert.equal(year(cascade, [["therapy", 45]], false).owe, 2 + 43 * 45);
  assert.deepEqual([false, true].map((v) => year(cascade, [["pcp", 4]], v).owe), [92, 82]);
  // Ambetter's free video doctors are for urgent needs, not therapy.
  assert.equal(year("61836WA0050036", [["urgent", 1]], true).owe, 0);
  assert.equal(year("61836WA0050036", [["therapy", 3]], true).owe, 47);
  // UHC's Cascade plans charge their urgent care copay for video.
  assert.equal(E.byVideo(plan("62650WA0020008"), item("virtual"), false).benefit, "urgent");
  assert.equal(E.byVideo(plan("49831WA1940005"), item("therapy"), true).video, undefined);
});

test("being willing to use video never costs more", () => {
  const care = ["pcp", "urgent", "therapy", "psych", "specialist", "mri_knee"].map((id) => ({ item: item(id), qty: 4 }));
  for (const { plans, designs } of [book, book26]) {
    for (const p of plans) {
      const run = (video) => E.simulate(p, designs[p.design], care, { fees: facility, video }).owe;
      // A free visit can leave more of the deductible to pay elsewhere, but never more than it saved.
      assert.ok(run(true) <= run(false) + 0.01, p.id);
    }
  }
});

test("Ambetter's Cascade Select plans use their own, smaller network", () => {
  const { carriers } = load("meta");
  const { places, doctors } = load("doctors");
  const bit = (id) => 1 << carriers.findIndex((c) => c.id === id);
  for (const { plans } of [book, book26]) {
    for (const p of plans) assert.equal(p.net === "ambetter-select", p.carrier === "ambetter" && p.name.includes("Cascade Select"), p.id);
  }
  const pacmed = doctors.filter((d) => places[d[2]] === "Pacmed Clinics");
  const covered = (id) => pacmed.filter((d) => d[3] & bit(id)).length;
  assert.ok(covered("ambetter-select") < 0.8 * covered("ambetter"), "only part of PacMed");
  assert.ok(item("therapy").price["ambetter-select"].mid > 0);
});

test("medicines follow each plan's own drug list", () => {
  const plan = (id) => book.plans.find((p) => p.id === id);
  const byCarrier = (c) => book.plans.find((p) => p.carrier === c && p.metal === "Gold");
  const regence = plan("87718WA2170013");
  for (const { plans } of [book, book26]) for (const p of plans) assert.ok(item("rx_sertraline").on[p.drugs], p.id);
  // Read by hand from Regence's 2027 list: Ozempic is tier 2 with prior authorization, Lipitor isn't listed.
  assert.deepEqual(E.coverage(regence, item("rx_ozempic")), { tier: 2, pa: true, st: false, ql: true, limit: "1 pen/28 days" });
  assert.deepEqual(E.coverage(regence, item("rx_atorvastatin_brand")), { out: true });
  // CHPW uses step therapy for Ozempic instead; Wellpoint doesn't list it; UnitedHealthcare's tier 1 is free.
  assert.equal(E.coverage(byCarrier("chpw"), item("rx_ozempic")).st, true);
  assert.equal(E.coverage(byCarrier("wellpoint"), item("rx_ozempic")).out, true);
  assert.equal(E.coverage(byCarrier("uhc"), item("rx_atorvastatin")).tier, 0);
});

test("an unlisted medicine is full price and counts toward nothing", () => {
  const regence = book.plans.find((p) => p.id === "87718WA2170013");
  const design = book.designs[regence.design];
  const brand = item("rx_atorvastatin_brand");
  const year = E.newYear(design);
  const [c] = E.visit(design, year, E.asListed(regence, brand), brand.price);
  assert.deepEqual([c.owe, c.planPays, c.why, year.oop, year.deductible], [brand.price, 0, "uncovered", 0, 0]);
  // Comparing plans, the generic is filled instead when the plan covers that.
  const swapped = E.asListed(regence, { ...brand, twinItem: item("rx_atorvastatin") }, true);
  assert.deepEqual([swapped.id, swapped.insteadOf.id, swapped.uncovered], ["rx_atorvastatin", "rx_atorvastatin_brand", undefined]);
  // Spending past the plan's limit on an uncovered medicine raises the worst case.
  const household = { ages: [40], income: null, size: 1 };
  const wegovy = [{ item: item("rx_wegovy"), qty: 12 }];
  const row = E.rankPlans(book, wegovy, household, { fees: facility }).rows.find((r) => r.plan.id === regence.id);
  assert.ok(row.worst > row.premium + row.design.oop_max + 12000);
  // A tier someone set themselves wins.
  assert.equal(E.asListed(regence, { ...brand, tierSet: true }).uncovered, undefined);
});

test("same-day diagnostic scopes charge one facility proxy and respect spending limits", () => {
  const pair = item("combined_scopes");
  assert.deepEqual(pair.codes, ["45380", "43239"]);
  assert.equal(pair.facility, "colonoscopy");
  for (const plans of [book26, book]) {
    for (const plan of plans.plans) {
      const design = E.designFor(plan, plans.designs, null);
      const price = E.priceFor(pair, plan.net || plan.carrier);
      const fee = facility[pair.facility].typical;
      const year = E.newYear(design);
      const claims = E.visit(design, year, pair, price, fee);
      assert.deepEqual(claims.map(c=>c.row), ["surgery", "facility"]);
      assert.equal(E.sum(claims,"allowed"), Math.round(100*(price+fee))/100);
      const extra = E.claim(design, {...year}, "facility", facility.endoscopy.typical);
      assert.ok(E.sum(claims,"owe")+extra.owe <= design.oop_max+0.01);
      const met = E.newYear(design, {paid:design.oop_max,met:design.deductible});
      assert.equal(E.sum(E.visit(design,met,pair,price,fee),"owe"),0);
    }
  }
});

test("an in-office procedure is billed on top of the visit it happens during", () => {
  const earwax = { ...item("earwax"), visitRow: "pcp" };
  const assert2 = (claims, rows) => assert.deepEqual(claims.map((c) => c.row), rows);
  const year = E.newYear(complete, { paid: 0, firstVisits: [9, 9] });
  const claims = E.visit(complete, year, earwax, 70, 0, 0, 110);
  assert2(claims, ["pcp", "surgery"]);
  // The visit gets the primary care copay; the procedure gets the plan's outpatient procedure share.
  assert.equal(claims[0].owe, E.claim(complete, E.newYear(complete, { firstVisits: [9, 9] }), "pcp", 110).owe);
  assert.equal(claims[1].row, earwax.benefit);
  // Without a visit price the procedure is priced alone, as before.
  assert2(E.visit(complete, E.newYear(complete), earwax, 70), ["surgery"]);
  // Free or preventive care never adds a visit.
  assert2(E.visit(complete, E.newYear(complete), { ...earwax, preventive: true }, 70, 0, 0, 110), ["preventive"]);
});

test("in-office procedures name the visit they ride on", () => {
  for (const id of ["earwax", "stitches", "biopsy", "freeze", "mole", "injection"]) {
    const it = item(id);
    assert.equal(it.benefit, "surgery", id);
    assert.ok(["pcp", "urgent", "specialist"].includes(it.visit), id);
    assert.ok(item(it.visit), `${id} visit ${it.visit}`);
  }
  assert.equal(item("earwax").alt, "urgent");
  assert.equal(item("stitches").alt, "pcp");
});

test("the yearly simulation charges the visit for in-office procedures", () => {
  const plan = book.plans.find((p) => p.design === "complete");
  const earwax = { ...item("earwax"), visitRow: "pcp", visitPrice: item("pcp").price };
  const alone = E.simulate(plan, complete, [{ item: { ...earwax, visitRow: null }, qty: 1 }]).owe;
  const withVisit = E.simulate(plan, complete, [{ item: earwax, qty: 1 }]).owe;
  assert.ok(withVisit > alone, `${withVisit} > ${alone}`);
});

test("earwax removal and stitches include modeled hospital outpatient facility fees", () => {
  const earwax = item("earwax");
  const stitches = item("stitches");
  assert.ok(earwax.hospital?.typical >= 100, "earwax hospital fee");
  assert.ok(stitches.hospital?.typical >= 350, "stitches hospital fee");

  const design = book26.designs.complete;
  const year = E.newYear(design, { paid: design.deductible, met: design.deductible });
  const claims = E.visit(design, year, { ...earwax, visitRow: "pcp" }, 87.88, 0, earwax.hospital.typical, 150);
  // $15 PCP copay + $75 surgery copay + $140 facility fee (below $350 facility copay)
  assert.equal(claims.length, 3);
  assert.equal(E.sum(claims, "owe"), 15 + 75 + earwax.hospital.typical);
});

test("multiple pregnant adults each qualify for Apple Health and count unborn babies", () => {
  // 3 adults (30, 28, 32), 2 pregnant now -> pregnancy household size = 5 (FPL = $38,680, 215% = $83,162)
  const help = E.financialHelp(book.plans, {
    ages: [30, 28, 32],
    income: 75000,
    size: 3,
    pregnancies: [{ age: 30, ended: false }, { age: 28, ended: false }],
  });
  assert.equal(help.pregnant, true);
  assert.equal(help.pregnantCount, 2);
  assert.deepEqual(help.ages, [32]);
  assert.equal(help.nobodyLeft, false);

  // Under-19 pregnancy entries are ignored since under-19 uses the 317% kids limit.
  const teen = E.financialHelp(book.plans, {
    ages: [17, 40],
    income: 60000,
    size: 2,
    pregnancies: [{ age: 17, ended: false }],
  });
  assert.equal(teen.pregnant, false);
  assert.equal(teen.pregnantCount, 0);
  assert.equal(teen.kids, 1);
  assert.deepEqual(teen.ages, [40]);
});

test("subgroupHelp allocates household APTC proportionally across split Marketplace plans", () => {
  const full = E.financialHelp(book.plans, { ages: [45, 30], income: 50000, size: 2 });
  assert.ok(full.credit > 0);
  const a = E.subgroupHelp(book.plans, full, [45]);
  const b = E.subgroupHelp(book.plans, full, [30]);
  // Older adult has higher benchmark premium -> larger share of household credit, and shares sum to full credit
  assert.ok(a.credit > b.credit);
  assert.ok(Math.abs((a.credit + b.credit) - full.credit) <= 0.02);
  assert.equal(a.stateAid + b.stateAid, full.stateAid);
  assert.equal(a.csr, full.csr);
});

test("missing service prices and premiums do not become free care or win the ranking", () => {
  const plan = book.plans.find(p => p.metal === "Silver");
  const h = { ages: [40], size: 1, income: 38000 };
  const input = { ...book, plans: [plan] };
  const premium = E.fullPremium(plan, h.ages);
  assert.equal(E.financialHelp([plan], h).benchmarkMissing, true);
  assert.equal(E.priceFor({ price: {} }, plan.carrier), null);
  assert.equal(E.priceFor({ price: {other: {mid: 100}} }, plan.carrier), 100);
  const unknown = [{item: {benefit: "pcp", price: {}}, qty: 1}];
  const estimate = E.rankPlans(input, unknown, h);
  assert.equal(estimate.rows.length, 0);
  assert.equal(estimate.unavailable[0].monthly, premium);
  const noBand = {...plan, premiums: []};
  assert.equal(E.netPremium(noBand, h.ages, estimate.help), null);
  const mixed = E.rankPlans({...book, plans: [noBand, plan]}, [], h);
  assert.deepEqual(mixed.rows.map(row => row.plan), [plan]);
  assert.equal(mixed.unavailable[0].monthly, null);
  assert.throws(() => E.claim(silver, E.newYear(silver), 'pcp', null), RangeError);
});
