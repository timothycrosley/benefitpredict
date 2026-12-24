//! The Python bridge owns request text before releasing the GIL.
//! There are no Python objects inside the calculation or its error handling.
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

/// Execute a contract v1 request and return its JSON result or structured error.
#[pyfunction]
fn execute_json(py: Python<'_>, request: String) -> PyResult<String> {
    py.detach(move || std::panic::catch_unwind(|| benefitpredict_contract::execute_json(&request)))
        .map_err(|_| PyRuntimeError::new_err("The native pricing engine failed"))
}

#[pymodule]
fn benefitpredict_native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("__version__", env!("CARGO_PKG_VERSION"))?;
    module.add_function(wrap_pyfunction!(execute_json, module)?)?;
    Ok(())
}
