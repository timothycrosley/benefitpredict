//! Single synchronous request per isolated wasm32 instance. The JS side
//! copies UTF-8 into a Rust-owned buffer, then reads the response before
//! reserving the next request. No allocator or ownership crosses the ABI.
use std::cell::RefCell;

thread_local! {
    static FRAME: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

#[no_mangle]
pub extern "C" fn bp_reserve(len: u32) -> *mut u8 {
    FRAME.with(|frame| {
        let mut bytes = frame.borrow_mut();
        bytes.clear();
        bytes.resize(len as usize, 0);
        bytes.as_mut_ptr()
    })
}

#[no_mangle]
pub extern "C" fn bp_execute() -> u32 {
    FRAME.with(|frame| {
        let mut bytes = frame.borrow_mut();
        let request = std::str::from_utf8(&bytes).unwrap_or_default();
        *bytes = benefitpredict_contract::execute_json(request).into_bytes();
        bytes.len() as u32
    })
}

#[no_mangle]
pub extern "C" fn bp_result() -> *const u8 {
    FRAME.with(|frame| frame.borrow().as_ptr())
}
