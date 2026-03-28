import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        shell: {
          bg: "var(--shell-bg)",
          panel: "var(--shell-panel)",
          elevated: "var(--shell-elevated)",
          border: "var(--shell-border)",
          ink: "var(--shell-ink)",
          muted: "var(--shell-muted)",
          accent: "var(--shell-accent)",
          success: "var(--shell-success)",
          warning: "var(--shell-warning)",
          danger: "var(--shell-danger)",
        },
        nos: {
          green:  "#70e000",   // LOW / success / healthy / approved
          yellow: "#ffee32",   // MEDIUM / warn / pending
          orange: "#ff9e00",   // HIGH / elevated
          red:    "#e3170a",   // CRITICAL / danger / error / revoke
        },
      },
      boxShadow: {
        chrome: "0 22px 80px rgba(0, 0, 0, 0.6)"
      }
    }
  },
  plugins: []
};

export default config;
