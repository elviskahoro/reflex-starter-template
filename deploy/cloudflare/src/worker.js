import { Container, getContainer } from "@cloudflare/containers";

export class ReflexApp extends Container {
  // Caddy in the image listens on $PORT and proxies the Reflex backend.
  defaultPort = 3000;
  sleepAfter = "10m";
  envVars = { PORT: "3000" };
}

export default {
  async fetch(request, env) {
    // Reflex keeps visitor state in-process: every request must reach the same instance.
    return getContainer(env.REFLEX_APP, "main").fetch(request);
  },
};
