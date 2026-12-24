use crate::Cents;

/// The caller resolves service-specific exceptions before submitting a claim.
#[derive(Clone, Copy, Debug)]
pub enum Benefit {
    Copay {
        daily: Cents,
        days: u16,
    },
    /// Fraction in [0, 1], e.g. 0.2 for 20%.
    Coinsurance(f64),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Deductible {
    Waived,
    Medical,
    Pharmacy,
}

#[derive(Clone, Copy, Debug)]
pub struct Claim {
    pub allowed: Cents,
    pub deductible: Deductible,
    pub benefit: Benefit,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CostShare {
    pub deductible: Cents,
    pub copay: Cents,
    pub coinsurance: Cents,
    pub owe: Cents,
    pub plan_pays: Cents,
    /// The out-of-pocket limit reduced the member's share.
    pub limited: bool,
}

/// Price a single event with the applicable deductible and out-of-pocket room.
/// Reject invalid rates, zero-day copays and charges outside exact JS cent range.
pub fn cost_share(claim: Claim, remaining: Cents, room: Cents) -> Option<CostShare> {
    let allowed = claim.allowed;
    if allowed.0 > (1 << 53) - 1 {
        return None;
    }
    let applicable = match claim.deductible {
        Deductible::Waived => Cents(0),
        _ => remaining.min(allowed),
    };
    let toward = applicable.min(room);
    let rest = allowed.0 - toward.0;
    let space = room.0 - toward.0;
    let (copay, coinsurance, limited) = match claim.benefit {
        Benefit::Copay { daily, days } => {
            if days == 0 || daily.0 > (1 << 53) - 1 {
                return None;
            }
            let amount = daily.0.saturating_mul(days.into()).min(rest);
            (amount.min(space), 0, amount > space)
        }
        Benefit::Coinsurance(rate) => {
            if !(0.0..=1.0).contains(&rate) {
                return None;
            }
            // Match the browser's rounding of the combined charge, including
            // fractional-cent coinsurance. Keep the ledger itself in cents.
            let share = (allowed.dollars() - toward.dollars()) * rate;
            let available = room.dollars() - toward.dollars();
            let total = toward.dollars() + share.min(available);
            let rounded = ((total + f64::EPSILON) * 100.0).round() as u64;
            let charge = rounded.saturating_sub(toward.0).min(space).min(rest);
            (0, charge, share > available)
        }
    };
    let owe = toward.0 + copay + coinsurance;
    Some(CostShare {
        deductible: toward,
        copay: Cents(copay),
        coinsurance: Cents(coinsurance),
        owe: Cents(owe),
        plan_pays: Cents(allowed.0 - owe),
        limited: applicable > room || limited,
    })
}

/// Remaining balances for one member with one shared out-of-pocket limit.
/// A missing separate pharmacy deductible routes prescriptions to medical.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PlanYear {
    pub medical_remaining: Cents,
    pub pharmacy_remaining: Option<Cents>,
    pub out_of_pocket_remaining: Cents,
}

impl PlanYear {
    /// Apply in billing order. An invalid event leaves all balances unchanged.
    pub fn apply(&mut self, claim: Claim) -> Option<CostShare> {
        let balance = match claim.deductible {
            Deductible::Pharmacy => self
                .pharmacy_remaining
                .as_mut()
                .unwrap_or(&mut self.medical_remaining),
            _ => &mut self.medical_remaining,
        };
        let result = cost_share(claim, *balance, self.out_of_pocket_remaining)?;
        balance.0 -= result.deductible.0;
        self.out_of_pocket_remaining.0 -= result.owe.0;
        Some(result)
    }
}
