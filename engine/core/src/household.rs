//! Remaining in-network balances. Source adapters resolve benefit terms before entry.
use crate::{cost_share, Benefit, Cents, Claim, CostShare, Deductible};

/// A filing may have a shared limit, or separate medical and pharmacy buckets.
/// Missing is distinct from an exhausted balance and from a genuinely uncapped one.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Limit {
    Unknown,
    Uncapped,
    Remaining(Cents),
}

impl Limit {
    fn ceiling(self, upper: u64) -> Option<u64> {
        match self {
            Self::Unknown => None,
            Self::Uncapped => Some(upper),
            Self::Remaining(n) => Some(n.0.min(upper)),
        }
    }

    fn spend(&mut self, amount: u64) {
        if let Self::Remaining(n) = self {
            n.0 = n.0.saturating_sub(amount);
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Buckets {
    pub medical: Limit,
    pub pharmacy: Option<Limit>,
}

impl Buckets {
    pub fn shared(limit: Limit) -> Self {
        Self {
            medical: limit,
            pharmacy: None,
        }
    }

    fn bucket(&mut self, pharmacy: bool) -> &mut Limit {
        if pharmacy {
            self.pharmacy.as_mut().unwrap_or(&mut self.medical)
        } else {
            &mut self.medical
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Balances {
    pub deductible: Buckets,
    pub out_of_pocket: Buckets,
    pub rx_sublimit: Limit,
}

impl Balances {
    /// Reduce both member and household balances using amounts already credited.
    /// Never add prior payments to the estimate for upcoming care.
    pub fn prior(&mut self, pharmacy: bool, deductible: Cents, paid: Cents) {
        self.deductible.bucket(pharmacy).spend(deductible.0);
        self.out_of_pocket.bucket(pharmacy).spend(paid.0);
        if pharmacy {
            self.rx_sublimit.spend(paid.0);
        }
    }

    fn effective(
        &mut self,
        pharmacy: bool,
        allowed: u64,
        ded: bool,
    ) -> Result<(u64, u64), ClaimError> {
        let mut room = self
            .out_of_pocket
            .bucket(pharmacy)
            .ceiling(allowed)
            .ok_or(ClaimError::MissingLimit)?;
        if pharmacy {
            room = self
                .rx_sublimit
                .ceiling(room)
                .ok_or(ClaimError::MissingLimit)?;
        }
        let remaining = if ded {
            self.deductible
                .bucket(pharmacy)
                .ceiling(allowed)
                .ok_or(ClaimError::MissingDeductible)?
        } else {
            0
        };
        Ok((remaining, room))
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ClaimError {
    MissingLimit,
    MissingDeductible,
    InvalidBenefit,
}

/// Resolved terms for one covered event. A pharmacy event can waive its
/// deductible and must still use the pharmacy spending limit.
#[derive(Debug, Clone, Copy)]
pub struct Terms {
    pub pharmacy: bool,
    pub after_deductible: bool,
    pub benefit: Benefit,
    pub total_cap: Option<Cents>,
    pub share_cap: Option<Cents>,
    pub credit_copay: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Payment {
    pub split: CostShare,
    /// May include an office copay. Never add this field to the bill.
    pub deductible_credit: Cents,
}

/// Resolve against both sets of balances before applying changes. On error
/// neither ledger is modified. For aggregate deductibles use an uncapped
/// individual deductible together with the finite family balance.
pub fn apply_covered(
    member: &mut Balances,
    family: &mut Balances,
    allowed: Cents,
    terms: Terms,
) -> Result<Payment, ClaimError> {
    let needs_ded = terms.after_deductible || terms.credit_copay;
    let (ind_ded, ind_room) = member.effective(terms.pharmacy, allowed.0, needs_ded)?;
    let (fam_ded, fam_room) = family.effective(terms.pharmacy, allowed.0, needs_ded)?;
    let remaining = ind_ded.min(fam_ded);
    let room = ind_room
        .min(fam_room)
        .min(terms.total_cap.unwrap_or(allowed).0);
    let claim = Claim {
        allowed,
        deductible: if terms.after_deductible {
            Deductible::Medical
        } else {
            Deductible::Waived
        },
        benefit: terms.benefit,
    };
    let mut split =
        cost_share(claim, Cents(remaining), Cents(room)).ok_or(ClaimError::InvalidBenefit)?;
    if let Some(cap) = terms.share_cap {
        if split.owe.0 - split.deductible.0 > cap.0 {
            split.copay = split.copay.min(cap);
            split.coinsurance = split.coinsurance.min(cap);
            split.owe = Cents(split.deductible.0 + cap.0);
            split.plan_pays = Cents(allowed.0 - split.owe.0);
        }
    }
    let deductible_credit = if terms.credit_copay {
        Cents(remaining.min(split.owe.0))
    } else {
        split.deductible
    };
    for ledger in [member, family] {
        ledger.prior(terms.pharmacy, deductible_credit, split.owe);
    }
    Ok(Payment {
        split,
        deductible_credit,
    })
}
