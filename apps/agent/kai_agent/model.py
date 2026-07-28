"""Bedrock model provider for the chat agent."""

from strands.models import BedrockModel

from kai_agent.config import AWS_REGION, MODEL_ID


def load_model() -> BedrockModel:
    """Nova 2 Lite via the EU inference profile. Auth is the runtime's IAM role."""
    return BedrockModel(model_id=MODEL_ID, region_name=AWS_REGION)
