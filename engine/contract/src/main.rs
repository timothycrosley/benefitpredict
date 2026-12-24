//! Streaming UTF-8 JSON Lines adapter. No filesystem, network or request logging.
use std::io::{self, BufRead, Write};

fn main() -> io::Result<()> {
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let output = benefitpredict_contract::execute_json(&line?);
        writeln!(out, "{output}")?;
        out.flush()?;
    }
    Ok(())
}
