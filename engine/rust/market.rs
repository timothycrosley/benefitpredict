//! County plans and provider prices, online or from a saved snapshot.
use serde::Deserialize;
use serde_json::Value;

#[derive(Debug, Deserialize)]
pub struct Market {
    pub version: u32,
    pub state: String,
    pub county: String,
    pub year: u16,
    pub code: String,
    pub revision: String,
    pub plans: Vec<Offering>,
    pub prices: Vec<Rate>,
}

#[derive(Debug, Deserialize)]
pub struct Offering {
    pub id: String,
    pub name: String,
    pub carrier: String,
    pub network: Option<String>,
    pub evidence: Option<String>,
    pub premiums_cents: Option<Vec<Option<u64>>>,
    pub benefits: Value,
    pub details: Value,
}

#[derive(Debug, Deserialize)]
pub struct Rate {
    pub network: String,
    pub provider_id: u64,
    pub provider: String,
    pub city: String,
    pub basis: String,
    pub role: String,
    pub modifier: Option<String>,
    pub snapshot: Option<String>,
    pub scope: Option<String>,
    pub evidence: Option<String>,
    pub cents: Vec<u64>,
}

impl Market {
    /// Fetch a verified county snapshot using the trusted benefitpredict-data
    /// CLI module installed by npm. Requires Node 22+. No temporary data files.
    pub fn download(
        cli: impl AsRef<std::path::Path>,
        state: &str,
        county: &str,
        year: u16,
        code: &str,
        zip: Option<&str>,
    ) -> std::io::Result<Self> {
        let mut node = std::process::Command::new("node");
        node.arg("--")
            .arg(cli.as_ref())
            .args([state, county, &year.to_string(), code]);
        if let Some(zip) = zip {
            node.arg(zip);
        }
        let output = node.output()?;
        if !output.status.success() {
            return Err(std::io::Error::other(
                String::from_utf8_lossy(&output.stderr).trim().to_owned(),
            ));
        }
        Ok(Self::read(output.stdout.as_slice())?)
    }

    /// Read a trusted export without network access.
    pub fn read(input: impl std::io::Read) -> serde_json::Result<Self> {
        let market: Self = serde_json::from_reader(input)?;
        if market.version != 1 {
            return Err(serde::de::Error::custom(
                "unsupported county snapshot version",
            ));
        }
        Ok(market)
    }

    /// Match within this snapshot only. A shared network may serve many plans.
    pub fn prices_for<'a>(&'a self, plan_id: &str) -> impl Iterator<Item = &'a Rate> {
        let network = self
            .plans
            .iter()
            .find(|p| p.id == plan_id)
            .and_then(|p| p.network.as_deref())
            .filter(|key| !key.is_empty());
        self.prices
            .iter()
            .filter(move |row| Some(row.network.as_str()) == network)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn local_lookup_preserves_amounts_and_unknowns() {
        let input = r#"{"version":1,"state":"DC","county":"11001","year":2026,"code":"00123","revision":"sample",
          "plans":[{"id":"a","name":"A","carrier":"Example","network":"one","benefits":null,"details":{}},
                   {"id":"b","name":"B","carrier":"Example","network":null,"benefits":null,"details":{}}],
          "prices":[{"network":"one","provider_id":0,"provider":"Office","city":"Town","basis":"negotiated","role":"primary","cents":[105,200]}]}"#;
        let market = Market::read(input.as_bytes()).unwrap();
        assert_eq!(market.prices_for("a").next().unwrap().cents, [105, 200]);
        assert_eq!(market.prices_for("b").count(), 0);
        assert_eq!(market.prices_for("missing").count(), 0);
        assert!(Market::read(input.replace("1,", "2,").as_bytes()).is_err());
    }
}
