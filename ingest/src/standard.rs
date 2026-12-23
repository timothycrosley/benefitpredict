//! Conservative preflight for single-document files. Any nonstandard schema
//! goes back through the member adapter. Read all strings, including skipped
//! fields, and reject duplicate keys rather than accepting a lossy parse.
use serde::de::{DeserializeSeed, Error, MapAccess, SeqAccess, Visitor};
use serde::Deserializer;
use std::fmt;
use std::io::{BufReader, Read};

#[derive(Clone, Copy, PartialEq)]
enum Field {
    Root,
    Items,
    Item,
    Providers,
    Provider,
    References,
    Id,
    Other,
}

impl<'de> DeserializeSeed<'de> for Field {
    type Value = ();
    fn deserialize<D: Deserializer<'de>>(self, de: D) -> Result<(), D::Error> {
        match self {
            Self::Root | Self::Item | Self::Provider => de.deserialize_map(self),
            Self::Items | Self::Providers | Self::References => de.deserialize_seq(self),
            _ => de.deserialize_any(self),
        }
    }
}

impl<'de> Visitor<'de> for Field {
    type Value = ();
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("a canonical TiC value")
    }
    fn visit_str<E: Error>(self, value: &str) -> Result<(), E> {
        if self == Self::Id && (!(1..=19).contains(&value.len())
            || !value.bytes().all(|c| c.is_ascii_digit()) || value.parse::<i64>().is_err()) {
            return Err(E::custom("invalid provider reference"));
        }
        Ok(())
    }
    fn visit_u64<E: Error>(self, value: u64) -> Result<(), E> {
        if self == Self::Id && value > i64::MAX as u64 {
            return Err(E::custom("provider reference overflow"));
        }
        Ok(())
    }
    fn visit_unit<E: Error>(self) -> Result<(), E> {
        if self == Self::Id {
            return Err(E::custom("invalid provider reference"));
        }
        Ok(())
    }
    fn visit_i64<E: Error>(self, _: i64) -> Result<(), E> { self.visit_unit() }
    fn visit_f64<E: Error>(self, _: f64) -> Result<(), E> { self.visit_unit() }
    fn visit_bool<E: Error>(self, _: bool) -> Result<(), E> { self.visit_unit() }
    fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<(), A::Error> {
        let child = match self {
            Self::Items => Self::Item,
            Self::Providers => Self::Provider,
            Self::References => Self::Id,
            Self::Id => return Err(A::Error::custom("nested provider reference")),
            _ => Self::Other,
        };
        while seq.next_element_seed(child)?.is_some() {}
        Ok(())
    }
    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<(), A::Error> {
        if self == Self::Id {return Err(A::Error::custom("invalid provider reference"));}
        let mut keys = Vec::with_capacity(8);
        while let Some(key) = map.next_key::<String>()? {
            if keys.len() >= 128 || keys.contains(&key) {
                return Err(A::Error::custom("duplicate or oversized object"));
            }
            let field = match (self, key.as_str()) {
                (Self::Root, "in_network") => Self::Items,
                (Self::Root, "provider_references") => Self::Providers,
                (Self::Item, "provider_references") | (_, "location" | "Price" |
                    "in_networks" | "negotiated_price") => return Err(A::Error::custom("adapter required")),
                (_, "provider_references") => Self::References,
                (_, "provider_group_id") => Self::Id,
                _ => Self::Other,
            };
            keys.push(key);
            map.next_value_seed(field)?;
        }
        if self == Self::Root && !keys.iter().any(|k| k=="in_network") {
            return Err(A::Error::custom("missing in_network"));
        }
        Ok(())
    }
}

pub fn check(reader: impl Read) -> serde_json::Result<()> {
    let mut de = serde_json::Deserializer::from_reader(BufReader::with_capacity(1024*1024,reader));
    Field::Root.deserialize(&mut de)?;
    de.end()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn adapter_boundaries() {
        assert!(check(br#"{"in_network":[{"negotiated_rates":[{"provider_references":[1,"2"]}]}]}"#.as_slice()).is_ok());
        for bad in [
            r#"{"in_network":[]} {}"#,
            r#"{"in_network":[],"in_network":[]}"#,
            r#"{"in_network":[{"key":1,"key":2}]}"#,
            r#"{"in_network":[{"provider_references":[1]}]}"#,
            r#"{"in_network":[{"negotiated_rates":[{"provider_references":[-1]}]}]}"#,
            r#"{"in_network":[{"negotiated_rates":[{"provider_references":[1.5]}]}]}"#,
            r#"{"in_network":[],"provider_references":[{"provider_group_id":"9223372036854775808"}]}"#,
            r#"{"in_network":[],"provider_references":[{"location":"external"}]}"#,
            r#"{"in_network":[{"Price":10}]}"#,
            r#"{"in_network":["#,
        ] {assert!(check(bad.as_bytes()).is_err(), "{bad}");}
        assert!(check(b"{\"in_network\":[],\"x\":\"\xff\"}".as_slice()).is_err());
    }
}
