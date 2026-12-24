#![doc = include_str!("README.md")]
#![forbid(unsafe_code)]

// Resolve the internal core imports to this crate when shipping one archive.
extern crate self as benefitpredict_core;
#[path = "core/src/lib.rs"]
mod pricing;
pub mod market;
pub use pricing::*;

#[path = "contract/src/lib.rs"]
mod contract;
pub use contract::{calculate, dispatch, execute_json, Issue, Request, VERSION};

impl std::fmt::Display for Issue {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}: {}", self.code, self.message)
    }
}

impl std::error::Error for Issue {}
