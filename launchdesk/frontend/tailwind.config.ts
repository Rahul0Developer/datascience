import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0b1220",
        panel: "#111a2e",
        edge: "#1f2c48",
        accent: "#6366f1",
      },
    },
  },
  plugins: [],
};

export default config;
