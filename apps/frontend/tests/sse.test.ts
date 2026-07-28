import { describe, expect, it } from 'vitest';

import { parseSse } from '../lib/sse';

function streamOf(...chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

function bytesOf(text: string): ReadableStream<Uint8Array> {
  const encoded = new TextEncoder().encode(text);
  return new ReadableStream({
    start(controller) {
      // One byte at a time: the worst case for buffering and multi-byte chars.
      for (const byte of encoded) controller.enqueue(new Uint8Array([byte]));
      controller.close();
    },
  });
}

async function collect(stream: ReadableStream<Uint8Array>): Promise<string[]> {
  const out: string[] = [];
  for await (const event of parseSse(stream)) out.push(event.data);
  return out;
}

describe('parseSse', () => {
  it('reads one event per blank-line-terminated block', async () => {
    expect(await collect(streamOf('data: a\n\ndata: b\n\n'))).toEqual(['a', 'b']);
  });

  it('handles CRLF line endings', async () => {
    expect(await collect(streamOf('data: a\r\n\r\ndata: b\r\n\r\n'))).toEqual(['a', 'b']);
  });

  it('joins multi-line data fields with newlines', async () => {
    expect(await collect(streamOf('data: line one\ndata: line two\n\n'))).toEqual([
      'line one\nline two',
    ]);
  });

  it('ignores comments and non-data fields', async () => {
    const stream = streamOf(': keep-alive\nevent: message\nid: 7\nretry: 100\ndata: payload\n\n');
    expect(await collect(stream)).toEqual(['payload']);
  });

  it('reassembles events split across chunk boundaries', async () => {
    expect(await collect(streamOf('data: hel', 'lo wor', 'ld\n\n'))).toEqual(['hello world']);
  });

  it('survives a split mid multi-byte character', async () => {
    // "25 µg" — the µ is two bytes, and the split lands between them.
    expect(await collect(bytesOf('data: {"text":"25 µg"}\n\n'))).toEqual([
      '{"text":"25 µg"}',
    ]);
  });

  it('does not truncate lines beyond 64KB', async () => {
    // A tool result carrying several document snippets exceeds the line cap
    // that some SSE readers impose; dropping it would lose evidence silently.
    const snippet = 'x'.repeat(100_000);
    const events = await collect(streamOf(`data: ${snippet}\n\n`));
    expect(events[0]).toHaveLength(100_000);
  });

  it('emits a trailing event that lacks its final blank line', async () => {
    expect(await collect(streamOf('data: last\n'))).toEqual(['last']);
  });

  it('skips blocks with no data field', async () => {
    expect(await collect(streamOf('event: ping\n\ndata: real\n\n'))).toEqual(['real']);
  });

  it('preserves a single leading space only', async () => {
    expect(await collect(streamOf('data:  indented\n\n'))).toEqual([' indented']);
  });
});
