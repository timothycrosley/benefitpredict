#!/usr/bin/env node
// Legacy command line, same server and handlers. Omitted state means WA.
import path from "node:path";
import { fileURLToPath } from "node:url";
import { main } from "./server.mjs";
export { createNodeHttpServer } from "./server.mjs";

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(true).catch((err) => {
    console.error(err.message);
    process.exitCode = 1;
  });
}
