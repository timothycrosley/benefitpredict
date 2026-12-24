use benefitpredict_core::policy::{Region, FEDERAL_2027};
use benefitpredict_core::{
    annual_total, cost_share, estimate, premium_for, Benefit, Cents, Claim, Deductible, PlanYear,
};

fn medical(allowed: u64, rate: f64) -> Claim {
    Claim {
        allowed: Cents(allowed),
        deductible: Deductible::Medical,
        benefit: Benefit::Coinsurance(rate),
    }
}

fn year() -> PlanYear {
    PlanYear {
        medical_remaining: Cents(10000),
        pharmacy_remaining: Some(Cents(2000)),
        out_of_pocket_remaining: Cents(15000),
    }
}

#[test]
fn only_required_rates_can_block_a_premium() {
    let mut band = [Some(Cents(100)); 51];
    band[0] = None;
    band[50] = Some(Cents(500));
    assert_eq!(
        premium_for(&band, &[5, 16, 70, 20, 19], 0),
        Some(Cents(800))
    );
    assert_eq!(premium_for(&band, &[5, 70], 0), None);
    assert_eq!(premium_for(&[Some(Cents(1)); 47], &[17], 0), None);
    assert_eq!(premium_for(&[Some(Cents(1)); 8], &[20], 8), None);
    assert_eq!(premium_for(&[], &[40], 0), None);
}

#[test]
fn credits_distinguish_zero_from_unknown() {
    let policy = FEDERAL_2027;
    assert_eq!(policy.poverty_guideline(Region::Alaska, 2), Cents(2705000));
    assert_eq!(
        policy.benchmark_credit(Cents(100000), Cents(2400000), 150.),
        Some(Cents(91400))
    );
    assert_eq!(
        policy.benchmark_credit(Cents(100), Cents(2400000), 150.),
        Some(Cents(0))
    );
    assert_eq!(
        policy.benchmark_credit(Cents(100), Cents(2400000), 99.),
        None
    );
    assert_eq!(policy.expected_share(400.01), None);
    assert_eq!(policy.expected_share(f64::NAN), None);
}

#[test]
fn deductible_then_coinsurance_then_limit() {
    let mut plan = year();
    let first = plan.apply(medical(20000, 0.2)).unwrap();
    assert_eq!(
        (first.deductible, first.coinsurance),
        (Cents(10000), Cents(2000))
    );
    assert_eq!(first.plan_pays, Cents(8000));
    assert!(!first.limited);
    let second = plan.apply(medical(20000, 0.2)).unwrap();
    assert_eq!(second.owe, Cents(3000));
    assert!(second.limited);
    assert_eq!(plan.apply(medical(20000, 0.2)).unwrap().owe, Cents(0));
}

#[test]
fn daily_copay_respects_pharmacy_balance_and_shared_limit() {
    let mut plan = year();
    let rx = Claim {
        allowed: Cents(6000),
        deductible: Deductible::Pharmacy,
        benefit: Benefit::Copay {
            daily: Cents(1500),
            days: 3,
        },
    };
    let q = plan.apply(rx).unwrap();
    assert_eq!((q.deductible, q.copay), (Cents(2000), Cents(4000)));
    assert_eq!(plan.pharmacy_remaining, Some(Cents(0)));
    assert_eq!(plan.medical_remaining, Cents(10000));
    let next = plan.apply(medical(15000, 0.5)).unwrap();
    assert_eq!(next.deductible, Cents(9000));
    assert_eq!(plan.medical_remaining, Cents(1000));
    assert!(next.limited);
}

#[test]
fn half_cents_round_once_and_bad_claims_leave_balances_intact() {
    assert_eq!(
        cost_share(medical(1, 0.5), Cents(0), Cents(1)).unwrap().owe,
        Cents(1)
    );
    let mut plan = year();
    for rate in [-0.1, 1.1, f64::NAN, f64::INFINITY] {
        assert_eq!(plan.apply(medical(50000, rate)), None);
        assert_eq!(plan, year());
    }
}

#[test]
fn partial_year_counts_only_new_spending_and_checks_overflow() {
    let starting = year();
    let quote = estimate(starting, Cents(30000), 6, [medical(15000, 0.2)]).unwrap();
    assert_eq!(quote.care, Cents(11000));
    assert_eq!(quote.total, Cents(191000));
    assert_eq!(quote.ending.out_of_pocket_remaining, Cents(4000));
    assert_eq!(starting, year());
    assert_eq!(annual_total(Cents(u64::MAX), Cents(0), 2), None);
    assert_eq!(estimate(starting, Cents(0), 0, []), None);
    assert_eq!(estimate(starting, Cents(0), 12, [medical(300, -1.)]), None);
}

#[test]
fn empty_households_and_zero_day_charges_are_not_free() {
    assert_eq!(premium_for(&[Some(Cents(1)); 51], &[], 0), None);
    let mut plan = year();
    let mut claim = medical(50000, 0.1);
    claim.benefit = Benefit::Copay {
        daily: Cents(100),
        days: 0,
    };
    assert_eq!(plan.apply(claim), None);
    assert_eq!(plan, year());
}
