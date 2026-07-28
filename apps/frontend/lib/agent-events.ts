/**
 * The agent's SSE wire protocol.
 *
 * Produced by apps/agent/kai_agent/events.py — the two must change together.
 */

export interface TextDeltaEvent {
  type: 'text_delta';
  text: string;
}

export interface ToolUseEvent {
  type: 'tool_use';
  tool_use_id: string;
  name: string;
  input: unknown;
}

export interface ToolResultEvent {
  type: 'tool_result';
  tool_use_id: string;
  name: string;
  content: string;
}

export interface Citation {
  source_file: string;
  line_range: string;
  snippet: string;
}

export interface CitationsEvent {
  type: 'citations';
  items: Citation[];
}

export interface ErrorEvent {
  type: 'error';
  message: string;
}

export interface DoneEvent {
  type: 'done';
}

export type AgentEvent =
  | TextDeltaEvent
  | ToolUseEvent
  | ToolResultEvent
  | CitationsEvent
  | ErrorEvent
  | DoneEvent;

export function parseAgentEvent(data: string): AgentEvent | null {
  try {
    const parsed: unknown = JSON.parse(data);
    if (!parsed || typeof parsed !== 'object') return null;
    const candidate = parsed as { type?: unknown };
    return typeof candidate.type === 'string' ? (parsed as AgentEvent) : null;
  } catch {
    return null;
  }
}
