"""AgentCore Runtime entrypoint.

The AgentCore SDK owns the HTTP contract: it serves POST /invocations and
GET /ping on port 8080 and turns each object this generator yields into an SSE
`data:` frame.

Conversation history is kept per AgentCore session. The runtime isolates
sessions from one another, so an in-process cache keyed by session id is all the
memory this agent needs.
"""

import logging
from collections.abc import AsyncIterator
from typing import Any

from bedrock_agentcore import BedrockAgentCoreApp
from strands import Agent

from kai_agent.config import PORT
from kai_agent.events import translate
from kai_agent.model import load_model
from kai_agent.prompts import PROVENANCE_RULES
from kai_agent.tools import ALL_TOOLS

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

app = BedrockAgentCoreApp()

_agents: dict[str, Agent] = {}


def agent_for(session_id: str) -> Agent:
    if session_id not in _agents:
        _agents[session_id] = Agent(
            model=load_model(),
            system_prompt=PROVENANCE_RULES,
            tools=ALL_TOOLS,
        )
    return _agents[session_id]


def prompt_from(payload: dict[str, Any]) -> str:
    prompt = payload.get("prompt")
    if isinstance(prompt, str) and prompt.strip():
        return prompt
    raise ValueError("request body must contain a non-empty 'prompt'")


@app.entrypoint
async def invoke(payload: dict[str, Any], context: Any) -> AsyncIterator[dict[str, Any]]:
    """Answer one turn, streaming wire-protocol events."""
    session_id = getattr(context, "session_id", None) or "default"

    try:
        prompt = prompt_from(payload)
    except ValueError as error:
        yield {"type": "error", "message": str(error)}
        return

    log.info("invocation session=%s prompt_chars=%d", session_id, len(prompt))
    agent = agent_for(session_id)

    async for event in translate(agent.stream_async(prompt)):
        yield event


if __name__ == "__main__":
    app.run(port=PORT)
