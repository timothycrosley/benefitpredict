// The ordering depends only on the person's inputs, never on the last click.
export function coverageOrder(age, eligible) {
  const order =
    age >= 65
      ? ["medicare", "workplace", "appleMember", "market"]
      : eligible
        ? ["appleMember", "market", "workplace", "medicare"]
        : ["market", "workplace", "appleMember", "medicare"];
  return { primary: order.slice(0, 2), other: [...order.slice(2), "none"] };
}
export const coverageLabels = {
  market: "Marketplace",
  workplace: "Workplace",
  medicare: "Medicare",
  appleMember: "Apple Health",
  none: "Uninsured",
};

// Keep the distinction from Medicare Advantage visible when choosing a plan.
export function coverageLabel(id, selected, labels = coverageLabels) {
  return id === "medicare" && selected !== id ? "Original Medicare (Parts A & B)" : labels[id];
}
