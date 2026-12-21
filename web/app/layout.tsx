import "@fontsource-variable/inter";
import "./style.css";
export const metadata = {
  title: "Inventory IQ • Retail Inventory Intelligence",
  description: "Weekly retail inventory and RFID reconciliation",
  robots: { index: false, follow: false },
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
