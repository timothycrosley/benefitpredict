//! Shared parameters mirrored from site/app/engine.js for the 2027 comparison.
//! This module does not determine eligibility or apply state supplements.

use crate::Cents;

#[derive(Debug, Clone, Copy)]
pub enum Region {
    ContiguousAndDc,
    Alaska,
    Hawaii,
}

pub struct FederalPolicy {
    // Base and additional person amounts, in whole dollars.
    guidelines: [(u64, u64); 3],
    // Lower/upper poverty percentages and contribution percentages.
    shares: &'static [(f64, f64, f64, f64)],
}

pub const FEDERAL_2027: FederalPolicy = FederalPolicy {
    guidelines: [(15960, 5680), (19950, 7100), (18360, 6530)],
    shares: &[
        (0., 133., 2.15, 2.15),
        (133., 150., 3.23, 4.3),
        (150., 200., 4.3, 6.78),
        (200., 250., 6.78, 8.66),
        (250., 300., 8.66, 10.22),
        (300., 400., 10.22, 10.22),
    ],
};

impl FederalPolicy {
    pub fn poverty_guideline(&self, region: Region, size: u16) -> Cents {
        let (base, extra) = self.guidelines[region as usize];
        Cents((base + extra * u64::from(size.saturating_sub(1))) * 100)
    }

    /// Fraction of annual income. Interior thresholds use the next interval.
    pub fn expected_share(&self, percent: f64) -> Option<f64> {
        let last = self.shares.last()?;
        if !(0.0..=last.1).contains(&percent) {
            return None;
        }
        let &(lo, hi, from, to) = self
            .shares
            .iter()
            .find(|&&(_, top, _, _)| percent < top)
            .unwrap_or(last);
        Some((from + (to - from) * (percent - lo) / (hi - lo)) / 100.0)
    }

    /// Monthly benchmark credit for an already screened household.
    /// Preserve the site's operation order at half-cent boundaries.
    pub fn benchmark_credit(&self, benchmark: Cents, income: Cents, percent: f64) -> Option<Cents> {
        if percent < 100.0 || benchmark.0 > (1 << 53) - 1 {
            return None;
        }
        let contribution = income.dollars() * self.expected_share(percent)? * 100.0 / 12.0;
        Some(Cents(
            (benchmark.0 as f64 - contribution).max(0.0).round() as u64
        ))
    }
}
