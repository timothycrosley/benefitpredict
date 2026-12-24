//! Profile a fixed synthetic subset of the portable wire workload.
use benefitpredict_contract::{dispatch, execute_json, Request};
use std::{
    hint::black_box,
    io::{self, Read},
    time::Instant,
};

fn main() {
    let mut raw = String::new();
    io::stdin().read_to_string(&mut raw).unwrap();
    let expected = execute_json(&raw);
    let mut parse = 0;
    let mut calculate = 0;
    let mut serialize = 0;
    let mut drop_time = 0;
    let loops = 200;
    let start = Instant::now();
    for _ in 0..loops {
        assert_eq!(black_box(execute_json(black_box(&raw))), expected);
    }
    let end_to_end = start.elapsed().as_nanos() / loops;
    for _ in 0..loops {
        let start = Instant::now();
        let req: Request = serde_json::from_str(black_box(&raw)).unwrap();
        parse += start.elapsed().as_nanos();
        let start = Instant::now();
        let v = dispatch(req).unwrap();
        calculate += start.elapsed().as_nanos();
        let start = Instant::now();
        black_box(serde_json::to_vec(&v).unwrap());
        serialize += start.elapsed().as_nanos();
        let start = Instant::now();
        drop(v);
        drop_time += start.elapsed().as_nanos();
    }
    println!(
        "{}",
        serde_json::json!({"request_bytes":raw.len(),"response_bytes":expected.len(),"iterations":loops,
 "parse_ns":parse/loops,"compute_and_allocate_ns":calculate/loops,"serialize_result_ns":serialize/loops,"release_ns":drop_time/loops,"envelope_end_to_end_ns":end_to_end})
    );
}
