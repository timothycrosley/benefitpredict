# Optional UniFFI experiment

This isolated crate exposes a single synchronous v1 envelope function. It has no UI, persistence, downloads or release configuration. It uses [UniFFI binding generation](https://mozilla.github.io/uniffi-rs/latest/bindings.html) with a locked 0.31.2 toolchain. Production integration should check transport failures separately from structured input errors, decode the complete result and run work away from the UI thread. The strings in the demos are smoke assertions only.

From the checkout root on Linux with Cargo and a populated WA test cache, run

```sh
export CARGO_TARGET_DIR="$PWD/build/engine-mobile/target"
out="$PWD/build/engine-mobile/generated"
cargo build --locked --features cli --manifest-path engine/mobile/Cargo.toml
cargo test --locked --manifest-path engine/mobile/Cargo.toml
"$CARGO_TARGET_DIR/debug/uniffi-bindgen" generate --no-format --language swift --language kotlin \
  --out-dir "$out" "$CARGO_TARGET_DIR/debug/libbenefitpredict_mobile.so"
node engine/benchmarks/profile.mjs > build/engine-mobile/market.json
kotlinc "$out/uniffi/benefitpredict_mobile/benefitpredict_mobile.kt" engine/mobile/Demo.kt \
  -classpath "$JNA_JAR" -include-runtime -d build/engine-mobile/demo.jar
java -Djna.library.path="$CARGO_TARGET_DIR/debug" -cp "build/engine-mobile/demo.jar:$JNA_JAR" DemoKt \
  < build/engine-mobile/market.json
```

Set JNA_JAR to the local Java Native Access jar. Verified on Linux with the embedded Kotlin compiler 2.2.21 from the local Gradle cache, JNA 5.6.0 and OpenJDK 25. The CLI Kotlin distribution above is an equivalent standalone setup. The zero and malformed request assertions passed. Output for 100 synthetic households on a real King plan matched the CLI byte for byte. The compiler and JNA emitted JVM restricted native access and deprecation warnings.

Swift source, module map and header generated. On a Mac build the library for the target architecture and pass the generated module map to swiftc to compile the generated Swift file and main.swift, linking libbenefitpredict_mobile. The engine workflow builds the macOS demo and compares the nine checked-in request responses with the Rust CLI. Verify its hosted result before claiming Swift compatibility. iOS packaging, Android builds, device execution and app lifecycle tests remain unverified.
