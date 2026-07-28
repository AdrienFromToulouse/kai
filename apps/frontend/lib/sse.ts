/**
 * Incremental Server-Sent Events parser.
 *
 * Written by hand rather than reached for off the shelf because the failure
 * modes matter here: a tool result carrying several document snippets easily
 * exceeds the line limits some parsers impose, and truncating one silently
 * drops evidence from an answer.
 */

export interface SseEvent {
  event?: string;
  data: string;
  id?: string;
}

/** Yields one event per blank-line-terminated block. */
export async function* parseSse(
  stream: ReadableStream<Uint8Array>,
): AsyncGenerator<SseEvent> {
  const reader = stream.getReader();
  // Streaming mode keeps multi-byte characters intact across chunk boundaries.
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  const drain = function* (block: string): Generator<SseEvent> {
    const event = parseBlock(block);
    if (event) yield event;
  };

  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });

      let boundary = nextBoundary(buffer);
      while (boundary !== null) {
        const block = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary.length);
        yield* drain(block);
        boundary = nextBoundary(buffer);
      }
    }

    buffer += decoder.decode();
    // A well-behaved producer ends with a blank line, but do not lose a final
    // event if it does not.
    if (buffer.trim()) yield* drain(buffer);
  } finally {
    reader.releaseLock();
  }
}

function nextBoundary(buffer: string): { index: number; length: number } | null {
  const lf = buffer.indexOf('\n\n');
  const crlf = buffer.indexOf('\r\n\r\n');

  if (lf === -1 && crlf === -1) return null;
  if (crlf !== -1 && (lf === -1 || crlf < lf)) return { index: crlf, length: 4 };
  return { index: lf, length: 2 };
}

function parseBlock(block: string): SseEvent | null {
  const dataLines: string[] = [];
  let eventName: string | undefined;
  let id: string | undefined;

  for (const rawLine of block.split('\n')) {
    const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine;
    if (!line || line.startsWith(':')) continue;

    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) value = value.slice(1);

    switch (field) {
      case 'data':
        dataLines.push(value);
        break;
      case 'event':
        eventName = value;
        break;
      case 'id':
        id = value;
        break;
      default:
        break; // retry, and anything unknown
    }
  }

  if (dataLines.length === 0) return null;
  return { event: eventName, data: dataLines.join('\n'), id };
}
