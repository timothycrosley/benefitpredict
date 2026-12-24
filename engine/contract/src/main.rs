//! Streaming UTF-8 JSON Lines adapter. No filesystem, network or request logging.
use std::io::{self, BufRead, Write};

fn main() -> io::Result<()> {
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().split(b'\n') {
        let bytes = line?;
        // Invalid UTF-8 is one invalid request. Never repair an identifier
        // with replacement characters or drop subsequent valid requests.
        let output =
            benefitpredict_contract::execute_json(std::str::from_utf8(&bytes).unwrap_or_default());
        writeln!(out, "{output}")?;
        out.flush()?;
    }
    Ok(())
}
