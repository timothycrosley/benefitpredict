use benefitpredict_core::household::{apply_covered, Balances, Buckets, Limit, Terms};
use benefitpredict_core::{cost_share, Benefit, Cents, Claim, Deductible};

#[test]
fn bounded_single_claim() {
    let mut cases = 0;
    for allowed in 0..=100 {
        for remaining in 0..=100 {
            for room in 0..=100 {
                for rate in [0.0, 0.1, 0.2, 0.5, 1.0] {
                    let c = Claim {
                        allowed: Cents(allowed),
                        deductible: Deductible::Medical,
                        benefit: Benefit::Coinsurance(rate),
                    };
                    let q = cost_share(c, Cents(remaining), Cents(room)).unwrap();
                    assert!(q.owe.0 <= allowed.min(room));
                    assert_eq!(q.deductible.0, remaining.min(allowed).min(room));
                    assert_eq!(q.deductible.0 + q.coinsurance.0, q.owe.0);
                    assert_eq!(q.owe.0 + q.plan_pays.0, allowed);
                    assert_eq!(q.copay, Cents(0));
                    cases += 1;
                }
            }
        }
    }
    assert_eq!(cases, 5_151_505);
    println!("bounded events: {cases}");
}

fn ledger(ded: u64, room: u64) -> Balances {
    Balances {
        deductible: Buckets {
            medical: Limit::Remaining(Cents(ded)),
            pharmacy: Some(Limit::Remaining(Cents(2))),
        },
        out_of_pocket: Buckets::shared(Limit::Remaining(Cents(room))),
        rx_sublimit: Limit::Uncapped,
    }
}
fn event(index: usize) -> Terms {
    Terms {
        pharmacy: index & 1 != 0,
        after_deductible: index & 2 != 0,
        benefit: if index & 4 == 0 {
            Benefit::Copay {
                daily: Cents(1),
                days: 2,
            }
        } else {
            Benefit::Coinsurance(0.5)
        },
        total_cap: None,
        share_cap: None,
        credit_copay: false,
    }
}
#[test]
fn bounded_family_sequences() {
    let mut cases = 0;
    for ded in 0..=3 {
        for room in 0..=5 {
            for sequence in 0..16usize.pow(3) {
                let mut people = [ledger(2, 4); 2];
                let mut family = ledger(ded, room);
                let mut spent = [0, 0];
                for step in 0..3 {
                    let index = (sequence >> (step * 4)) & 15;
                    let who = index >> 3;
                    let other = people[1 - who];
                    let old = people[who];
                    let old_family = family;
                    let q = apply_covered(&mut people[who], &mut family, Cents(3), event(index))
                        .unwrap();
                    assert_eq!(other, people[1 - who]);
                    assert_eq!(q.split.owe.0 + q.split.plan_pays.0, 3);
                    assert!(q.split.copay.0 <= 2);
                    assert!(q.deductible_credit.0 <= q.split.owe.0);
                    spent[who] += q.split.owe.0;
                    assert!(spent[who] <= 4 && spent[0] + spent[1] <= room);
                    assert_eq!(
                        family.out_of_pocket.medical,
                        Limit::Remaining(Cents(room - spent[0] - spent[1]))
                    );
                    if index & 1 == 0 {
                        assert_eq!(people[who].deductible.pharmacy, old.deductible.pharmacy);
                        assert_eq!(family.deductible.pharmacy, old_family.deductible.pharmacy);
                    } else {
                        assert_eq!(people[who].deductible.medical, old.deductible.medical);
                        assert_eq!(family.deductible.medical, old_family.deductible.medical);
                    }
                }
                cases += 1;
            }
        }
    }
    assert_eq!(cases, 98304);
    println!("ordered family sequences: {cases}");
}

#[test]
fn aggregate_and_unknown_limits() {
    let mut member = ledger(2, 10);
    member.deductible.medical = Limit::Uncapped;
    let mut family = ledger(5, 10);
    let pay = apply_covered(&mut member, &mut family, Cents(5), event(2)).unwrap();
    assert_eq!(pay.deductible_credit, Cents(5));
    assert_eq!(family.deductible.medical, Limit::Remaining(Cents(0)));
    member.deductible.pharmacy = Some(Limit::Unknown);
    let old = (member, family);
    assert!(apply_covered(&mut member, &mut family, Cents(5), event(3)).is_err());
    assert_eq!((member, family), old);
    let rx = apply_covered(&mut member, &mut family, Cents(5), event(1)).unwrap();
    assert_eq!(rx.split.owe, Cents(2));
}
