import Image from 'next/image';

import { Chat } from '@/components/chat';
import { IntelligencePanel } from '@/components/intelligence-panel';

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-[1600px] flex-col gap-4 p-4 lg:p-6">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {/* Decorative: the wordmark beside it already names the product, so
            announcing it again would just be noise for a screen reader. */}
        <Image src="/kai-mark.png" alt="" width={32} height={32} priority className="rounded-md" />
        <h1 className="text-xl font-semibold tracking-tight">kai</h1>
        <p className="text-sm text-[var(--color-muted)]">Product intelligence</p>
      </header>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Chat />
        <IntelligencePanel />
      </div>
    </main>
  );
}
