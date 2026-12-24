//! Pricing primitives for resolved insurance terms. No I/O or global household state.
#![forbid(unsafe_code)]

mod claims;
pub mod household;
pub mod policy;
pub use claims::{cost_share, Benefit, Claim, CostShare, Deductible, PlanYear};

/// Nonnegative US cents, including premium bands and annual household income.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord)]
pub struct Cents(pub u64);

impl Cents {
    fn dollars(self) -> f64 {
        self.0 as f64 / 100.0
    }
}

/// Price a household using an age band (51), adult-only band (47), household
/// tier (8) or single-person flat rate (1). Missing required rates stay unknown.
pub fn premium_for(band: &[Option<Cents>], ages: &[u8], tier: usize) -> Option<Cents> {
    if ages.is_empty() {
        return None;
    }
    match band.len() {
        1 if ages.len() == 1 => band[0],
        8 => band.get(tier).copied().flatten(),
        47 if ages.len() == 1 => band[usize::from(ages[0].min(64).checked_sub(18)?)],
        51 => {
            // Only the three oldest under 21 contribute. Count first so an
            // unrated younger child with a missing rate cannot invalidate a quote.
            let mut children = [0usize; 7];
            let mut total = 0u64;
            for &age in ages {
                let index = usize::from(age.clamp(14, 64) - 14);
                if age < 21 {
                    children[index] += 1;
                } else {
                    total = total.checked_add(band[index]?.0)?;
                }
            }
            let mut slots = 3;
            for (index, count) in children.into_iter().enumerate().rev() {
                let rated = count.min(slots);
                if rated > 0 {
                    total = total.checked_add(band[index]?.0.checked_mul(rated as u64)?)?;
                    slots -= rated;
                }
            }
            Some(Cents(total))
        }
        _ => None,
    }
}

/// Combine the monthly premium after credits with the period's total care cost.
pub fn annual_total(monthly: Cents, care: Cents, months: u8) -> Option<Cents> {
    if !(1..=12).contains(&months) {
        return None;
    }
    monthly
        .0
        .checked_mul(months.into())?
        .checked_add(care.0)
        .map(Cents)
}

/// Cost of a sequence of covered claims and the remaining member balances.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Estimate {
    pub premiums: Cents,
    pub care: Cents,
    pub total: Cents,
    pub ending: PlanYear,
}

/// Compare scenarios from the same starting balances without mutating them.
/// Claims must be in billing order, priced for this plan and within the period.
/// An unresolved event invalidates the estimate instead of becoming free care.
pub fn estimate(
    starting: PlanYear,
    monthly: Cents,
    months: u8,
    claims: impl IntoIterator<Item = Claim>,
) -> Option<Estimate> {
    let premiums = annual_total(monthly, Cents(0), months)?;
    let mut ending = starting;
    for claim in claims {
        ending.apply(claim)?;
    }
    let care = Cents(starting.out_of_pocket_remaining.0 - ending.out_of_pocket_remaining.0);
    let total = Cents(premiums.0.checked_add(care.0)?);
    Some(Estimate {
        premiums,
        care,
        total,
        ending,
    })
}
