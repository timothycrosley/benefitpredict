// County registrations share the existing cache protocol. Only allow scope
// below a market and county. Never intercept home, API or other markets.
if (!/^\/[a-z]{2}\/[a-z0-9-]+\/$/.test(new URL(self.registration.scope).pathname)) {
  throw new Error('Expected a single county');
}
importScripts('/wa/household-sw.js');
