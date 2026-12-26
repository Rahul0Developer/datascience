import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "LaunchDesk — AI-Assisted Workflow Management",
  description:
    "Turn client business requests into approved task plans, Kanban delivery and automated webhooks.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
