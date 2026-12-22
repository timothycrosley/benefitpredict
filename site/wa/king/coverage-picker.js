import { isAppleHealthEligible } from "./people.js?v=73019d446f";
import { coverageControl, coverageLabel, coverageLabels as labels, coverageOrder } from "../../coverage-options.js?v=69ef0e95c4";

// Apple Health shares the original plan comparison, selection and care workflow.
// Remember an explicit choice even without an income or a selected plan.
export function appleShopper(person, state) {
  if (person.coverage !== "market") return false;
  if (person.selectedPlan) return person.selectedPlan.kind === "apple";
  if (person.coverageSource === "apple") return true;
  return (
    person.coverageSource !== "manual" && isAppleHealthEligible(person, state.people, state.income, state.size)
  );
}

export function coverageChoices(person, state) {
  const apple = isAppleHealthEligible(person, state.people, state.income, state.size);
  const selected = appleShopper(person, state) ? "appleMember" : person.coverage;
  return { ...coverageOrder(person.age, apple), selected };
}

export function chooseForPerson(person, coverage) {
  if (!Object.hasOwn(labels, coverage)) return;
  const apple = coverage === "appleMember";
  person.coverageSource = apple ? "apple" : "manual";
  if (apple) coverage = "market";
  if (person.coverage === coverage && (coverage !== "market" || (person.selectedPlan?.kind === "apple") === apple))
    return;
  delete person.scenario;
  person.selectedPlan = null;
  person.coverage = coverage;
}

// Only a new, uncommitted shopper gets an age default. A correction can undo
// that default until the user picks a plan or enters a Medicare scenario.
export function applyAgeDefault(person) {
  if (person.selectedPlan || ["manual", "apple"].includes(person.coverageSource) || person.workplace?.payer)
    return false;
  if (person.age >= 65 && person.coverage === "market") {
    person.coverage = "medicare";
    person.coverageSource = "age";
    return true;
  }
  if (
    person.age < 65 &&
    person.coverage === "medicare" &&
    person.coverageSource === "age" &&
    !Object.keys(person.scenario || {}).length
  ) {
    person.coverage = "market";
    delete person.coverageSource;
    delete person.scenario;
    return true;
  }
  return false;
}

export function coverageHint(person) {
  if (person.coverage === "unresolved")
    return "Your previous coverage is outside this calculator. Choose current coverage to resume estimates.";
  if (
    person.age >= 65 &&
    person.coverage === "market" &&
    person.coverageSource !== "apple" &&
    person.selectedPlan?.kind !== "apple"
  )
    return "Full Marketplace prices shown. Eligibility for premium-free Medicare Part A can prevent savings.";
  if (person.age >= 65 && person.coverage === "workplace")
    return "If you also have Medicare, check which plan pays first.";
  return "";
}

function options(ids, selected) {
  return ids
    .map((id) => `<option value="${id}" ${selected === id ? "selected" : ""}>${coverageLabel(id, selected)}</option>`)
    .join("");
}

export function wizardChoices(person, state) {
  const { primary, other, selected } = coverageChoices(person, state);
  return options(primary, selected) + `<optgroup label="Other">${options(other, selected)}</optgroup>`;
}

export function drawCoveragePicker(root, person, state) {
  const { primary, other, selected } = coverageChoices(person, state);
  coverageControl(root, { primary, other, selected }, labels);
}
