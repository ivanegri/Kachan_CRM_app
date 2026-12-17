import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CRM Kachan",
  description: "CRM Político/Pessoal com Motor WhatsApp Cloud API",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}
