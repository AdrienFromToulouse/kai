'use client';

import { useChat } from '@ai-sdk/react';
import { DefaultChatTransport } from 'ai';
import { useEffect, useMemo, useRef, useState } from 'react';

import { getSessionId, resetSessionId } from '@/lib/session';
import { Message } from './message';

const SUGGESTIONS = [
  'How much Vitamin B12 is in one capsule of MoleQlar Vitamin B Komplex?',
  'Is Vitabiotics Wellwoman Original suitable for vegans?',
  'What is the official EU/UK retail price of Ritual Essential for Women?',
  'The UK listing for Ritual claims it "boosts your immune system." Is that compliant?',
];

export function Chat() {
  const [threadId, setThreadId] = useState('');
  const [input, setInput] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => setThreadId(getSessionId()), []);

  const transport = useMemo(
    () =>
      new DefaultChatTransport({
        api: '/api/chat',
        body: () => ({ threadId: threadId || getSessionId() }),
      }),
    [threadId],
  );

  const { messages, sendMessage, status, error, setMessages } = useChat({ transport });

  const busy = status === 'submitted' || status === 'streaming';

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages]);

  const submit = (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    setInput('');
    void sendMessage({ text: trimmed });
  };

  const newChat = () => {
    setThreadId(resetSessionId());
    setMessages([]);
  };

  return (
    <section className="flex min-h-[32rem] flex-col overflow-hidden rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)]">
      <header className="flex items-center justify-between border-b border-[var(--color-line)] px-4 py-2.5">
        <h2 className="text-sm font-semibold">Ask</h2>
        <button
          type="button"
          onClick={newChat}
          className="rounded-md border border-[var(--color-line)] px-2 py-1 text-xs text-[var(--color-muted)] transition hover:border-[var(--color-accent)] hover:text-[var(--color-accent)]"
        >
          New chat
        </button>
      </header>

      <div ref={scrollRef} className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
        {messages.length === 0 ? (
          <div className="space-y-3">
            <p className="text-sm text-[var(--color-muted)]">
              Answers come only from the eight source documents. When the sources have no
              answer, kai says so rather than guessing.
            </p>
            <div className="flex flex-col gap-1.5">
              {SUGGESTIONS.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  onClick={() => submit(suggestion)}
                  className="rounded-lg border border-[var(--color-line)] px-3 py-2 text-left text-xs text-[var(--color-ink)] transition hover:border-[var(--color-accent)] hover:text-[var(--color-accent)]"
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((message) => <Message key={message.id} message={message} />)
        )}

        {status === 'submitted' && (
          <p className="text-xs text-[var(--color-muted)]">Thinking…</p>
        )}

        {error && (
          <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-[var(--color-blocked)]">
            {error.message}
          </p>
        )}
      </div>

      <form
        onSubmit={(event) => {
          event.preventDefault();
          submit(input);
        }}
        className="flex gap-2 border-t border-[var(--color-line)] px-4 py-3"
      >
        <input
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder="Ask about dosage, ingredients, claims or prices…"
          className="flex-1 rounded-lg border border-[var(--color-line)] px-3 py-2 text-sm outline-none focus:border-[var(--color-accent)]"
        />
        <button
          type="submit"
          disabled={busy || !input.trim()}
          className="rounded-lg bg-[var(--color-accent)] px-3.5 py-2 text-sm font-medium text-white transition disabled:cursor-not-allowed disabled:opacity-40"
        >
          Send
        </button>
      </form>
    </section>
  );
}
