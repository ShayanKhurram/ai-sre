// Ten times the steady rate. Runs alongside steady.js during the traffic-spike drill.
import { arrivals } from "./common.js";
export { browse, purchase } from "./common.js";

const DURATION = __ENV.DURATION || "10m";

export const options = {
  discardResponseBodies: true,
  // A new connection per request, so load spreads across pods as they are added.
  noConnectionReuse: true,
  scenarios: {
    browse: arrivals("browse", 120, DURATION),
    purchase: arrivals("purchase", 40, DURATION),
  },
};
