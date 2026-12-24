use benefitpredict_core::{
    cost_share, estimate, premium_for, Benefit, Cents, Claim, Deductible, PlanYear,
};
use std::time::Instant;

fn report(label: &str, n: u64, start: Instant, sum: u64) {
    let ns = start.elapsed().as_nanos();
    println!("{label} {n} {ns} {sum}");
}

fn splits(label: &str, claims: &[Claim], n: u64) {
    let mut sum = 0;
    let start = Instant::now();
    for i in 0..n {
        let payment = cost_share(
            claims[(i % 4096) as usize],
            Cents(i % 17003),
            Cents(i % 65003),
        )
        .unwrap();
        sum += payment.owe.0;
    }
    report(label, n, start, sum);
}

fn main() {
    let mut copays = Vec::new();
    let mut coins = Vec::new();
    let mut mixed = Vec::new();
    for i in 0..4096 {
        let allowed = Cents((i * 7919) % 120001);
        let deductible = if i % 3 == 0 {
            Deductible::Waived
        } else {
            Deductible::Medical
        };
        let flat = Claim {
            allowed,
            deductible,
            benefit: Benefit::Copay {
                daily: Cents(1500 + i),
                days: 2,
            },
        };
        let rate = Claim {
            allowed,
            deductible,
            benefit: Benefit::Coinsurance(0.20),
        };
        copays.push(flat);
        coins.push(rate);
        mixed.push(if i % 2 == 0 { flat } else { rate });
    }
    let n = 2000000;
    splits("copay", &copays, n);
    splits("coinsurance", &coins, n);
    splits("mixed", &mixed, n);

    let band: Vec<_> = (0..51).map(|i| Some(Cents(18000 + 931 * i))).collect();
    let mut sum = 0;
    let start = Instant::now();
    for i in 0..n {
        let ages = [(21 + i % 44) as u8, 36, 8, 12, 16, (i % 21) as u8];
        sum += premium_for(&band, &ages, 0).unwrap().0;
    }
    report("family", n, start, sum);

    let households: Vec<[u8; 6]> = (0..4096)
        .map(|i| {
            [
                (21 + (i * 13) % 44) as u8,
                (21 + (i * 17) % 43) as u8,
                (i % 21) as u8,
                ((i * 7) % 19) as u8,
                ((i * 11) % 21) as u8,
                ((i * 5) % 18) as u8,
            ]
        })
        .collect();
    let mut sum = 0;
    let start = Instant::now();
    for i in 0..n {
        sum += premium_for(&band, &households[(i % 4096) as usize], 0)
            .unwrap()
            .0;
    }
    report("varied", n, start, sum);

    let year = PlanYear {
        medical_remaining: Cents(150000),
        pharmacy_remaining: None,
        out_of_pocket_remaining: Cents(450000),
    };
    let mut sum = 0;
    let start = Instant::now();
    for i in 0..250000 {
        let offset = (i % 512) as usize * 8;
        sum += estimate(
            year,
            Cents(35000 + i % 1000),
            12,
            mixed[offset..offset + 8].iter().copied(),
        )
        .unwrap()
        .total
        .0;
    }
    report("year", 250000, start, sum);
}
