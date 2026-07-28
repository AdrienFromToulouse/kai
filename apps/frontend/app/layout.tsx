import type { Metadata } from 'next';

import './globals.css';

export const metadata: Metadata = {
  title: 'kai — product intelligence',
  description:
    'Ask questions about three EU/UK supplement products and review the intelligence table. Every answer cites its source.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
