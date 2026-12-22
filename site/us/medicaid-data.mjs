// Complete index for offline audits and tests. The calculator requests
// only the selected market using the same versioned file map.
import { guides, guideURL } from '../app/guides.js';
export default Object.fromEntries(await Promise.all(Object.keys(guides).map(async state =>
  [state, (await import(guideURL(state))).default]
)));
