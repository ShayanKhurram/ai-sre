// About 20 requests/s: 12 browse requests plus 4 purchases of 2 requests each.
import { arrivals } from "./common.js";
export { browse, purchase } from "./common.js";

const DURATION = __ENV.DURATION || "720h";

export const options = {
  discardResponseBodies: true,
  // A new connection per request, so load spreads across pods as they are added.
  noConnectionReuse: true,
  scenarios: {
    browse: arrivals("browse", 12, DURATION),
    purchase: arrivals("purchase", 4, DURATION),
  },
};
