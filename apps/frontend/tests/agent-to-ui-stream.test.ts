import type { UIMessageStreamWriter } from 'ai';
import { describe, expect, it } from 'vitest';

import { AgentRunError, pipeAgentStream } from '../lib/agent-to-ui-stream';

function sseOf(events: unknown[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const event of events) {
        controller.enqueue(encoder.encode(`data: ${JSON.stringify(event)}\n\n`));
      }
      controller.close();
    },
  });
}

function recorder() {
  const chunks: Record<string, unknown>[] = [];
  const writer = {
    write: (chunk: Record<string, unknown>) => chunks.push(chunk),
  } as unknown as UIMessageStreamWriter;
  return { chunks, writer };
}

const SEARCH_OUTPUT = JSON.stringify({
  results: [
    {
      source_file: '05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt',
      line_range: '10-10',
      snippet: 'Vitam1n B12 (Methylcobalam1n) 25 ug',
    },
  ],
});

describe('pipeAgentStream', () => {
  it('brackets text deltas with a start and an end', async () => {
    const { chunks, writer } = recorder();

    await pipeAgentStream(
      sseOf([
        { type: 'text_delta', text: 'Wellwoman ' },
        { type: 'text_delta', text: 'is not vegan.' },
        { type: 'done' },
      ]),
      writer,
    );

    expect(chunks.map((chunk) => chunk.type)).toEqual([
      'text-start',
      'text-delta',
      'text-delta',
      'text-end',
    ]);
    expect(chunks[1]).toMatchObject({ delta: 'Wellwoman ' });
  });

  it('opens the text block only once a delta arrives', async () => {
    const { chunks, writer } = recorder();

    await pipeAgentStream(sseOf([{ type: 'done' }]), writer);

    expect(chunks).toEqual([]);
  });

  it('maps tool use and result onto AI SDK tool parts', async () => {
    const { chunks, writer } = recorder();

    await pipeAgentStream(
      sseOf([
        {
          type: 'tool_use',
          tool_use_id: 't1',
          name: 'get_product_facts',
          input: { product: 'wellwoman-original' },
        },
        { type: 'tool_result', tool_use_id: 't1', name: 'get_product_facts', content: '{"facts":[]}' },
        { type: 'done' },
      ]),
      writer,
    );

    expect(chunks[0]).toEqual({
      type: 'tool-input-available',
      toolCallId: 't1',
      toolName: 'get_product_facts',
      input: { product: 'wellwoman-original' },
    });
    expect(chunks[1]).toEqual({
      type: 'tool-output-available',
      toolCallId: 't1',
      output: { facts: [] },
    });
  });

  it('turns citations into data parts that keep the snippet verbatim', async () => {
    const { chunks, writer } = recorder();

    await pipeAgentStream(
      sseOf([
        { type: 'tool_use', tool_use_id: 't1', name: 'search_knowledge_base', input: {} },
        { type: 'tool_result', tool_use_id: 't1', name: 'search_knowledge_base', content: SEARCH_OUTPUT },
        {
          type: 'citations',
          items: [
            {
              source_file: '05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt',
              line_range: '10-10',
              snippet: 'Vitam1n B12 (Methylcobalam1n) 25 ug',
            },
          ],
        },
        { type: 'done' },
      ]),
      writer,
    );

    const citation = chunks.find((chunk) => chunk.type === 'data-citation');
    expect(citation).toMatchObject({
      type: 'data-citation',
      data: {
        source_file: '05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt',
        line_range: '10-10',
        snippet: 'Vitam1n B12 (Methylcobalam1n) 25 ug',
      },
    });
  });

  it('gives each citation a distinct id', async () => {
    const { chunks, writer } = recorder();

    await pipeAgentStream(
      sseOf([
        {
          type: 'citations',
          items: [
            { source_file: 'a.md', line_range: '1-1', snippet: 'one' },
            { source_file: 'b.md', line_range: '2-2', snippet: 'two' },
          ],
        },
        { type: 'done' },
      ]),
      writer,
    );

    const ids = chunks.filter((chunk) => chunk.type === 'data-citation').map((chunk) => chunk.id);
    expect(new Set(ids).size).toBe(2);
  });

  it('keeps non-JSON tool output as a string rather than dropping it', async () => {
    const { chunks, writer } = recorder();

    await pipeAgentStream(
      sseOf([
        { type: 'tool_result', tool_use_id: 't1', name: 'get_flags', content: 'plain text' },
        { type: 'done' },
      ]),
      writer,
    );

    expect(chunks[0]).toMatchObject({ output: 'plain text' });
  });

  it('raises on an error event so the route can surface it', async () => {
    const { writer } = recorder();

    await expect(
      pipeAgentStream(
        sseOf([{ type: 'text_delta', text: 'partial' }, { type: 'error', message: 'model throttled' }]),
        writer,
      ),
    ).rejects.toThrow(AgentRunError);
  });

  it('closes the text block when the stream ends without a done event', async () => {
    const { chunks, writer } = recorder();

    await pipeAgentStream(sseOf([{ type: 'text_delta', text: 'cut short' }]), writer);

    expect(chunks.at(-1)).toMatchObject({ type: 'text-end' });
  });

  it('ignores unknown event types and malformed frames', async () => {
    const { chunks, writer } = recorder();
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode('data: not json\n\n'));
        controller.enqueue(encoder.encode('data: {"type":"future_event"}\n\n'));
        controller.enqueue(encoder.encode('data: {"type":"text_delta","text":"ok"}\n\n'));
        controller.enqueue(encoder.encode('data: {"type":"done"}\n\n'));
        controller.close();
      },
    });

    await pipeAgentStream(stream, writer);

    expect(chunks.map((chunk) => chunk.type)).toEqual(['text-start', 'text-delta', 'text-end']);
  });
});
