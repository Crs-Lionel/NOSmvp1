import "./globals.css";

import type { Metadata } from "next";
import { AppProviders } from "@/providers/app-providers";
import { WorkspaceShell } from "@/components/shell/workspace-shell";

export const metadata: Metadata = {
  title: "Narrative OS",
  description: "Narrative-centric intelligence and response operations."
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className="bp6-dark" data-bp-color-scheme="dark">
      <body className="bp6-dark" data-bp-color-scheme="dark">
        <AppProviders>
          <WorkspaceShell>{children}</WorkspaceShell>
        </AppProviders>
      </body>
    </html>
  );
}
