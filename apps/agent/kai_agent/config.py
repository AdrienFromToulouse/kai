"""Agent configuration. Shared resource names come from kai_core.config."""

import os

from kai_core import config as core_config

MODEL_ID = core_config.MODEL_ID
AWS_REGION = core_config.AWS_REGION

#: AgentCore Runtime fixes this at 8080 and injects it; the SDK default matches.
PORT = int(os.getenv("PORT", "8080"))
