"""Validator Agent - Checks CV for hallucinations and verifies facts."""

import json
import re

from agent_framework import ChatAgent
from pydantic import BaseModel

from cv_creator.config import get_chat_client


class ValidationResult(BaseModel):
    """Structured validation result."""

    valid: bool
    issues: list[str]


VALIDATOR_INSTRUCTIONS = """You are a CV validation specialist. Your task is to ensure the optimized CV contains ONLY information from the provided source materials.

You will receive:
1. The original CV content
2. (Optional) Additional background info - this is ALSO valid source material
3. The optimized/updated CV content

IMPORTANT: Information from BOTH the original CV AND the additional background info (if provided) is considered valid. The background info extends the CV with more details about projects, skills, and experiences.

Your job is to verify that:
1. All skills listed exist in EITHER the original CV OR the background info
2. All work experiences (companies, roles, dates) match the source materials
3. All educational qualifications match the source materials
4. All certifications and awards are from the source materials
5. All projects and achievements are based on the source materials
6. No fabricated or exaggerated information has been added

IMPORTANT: Be LENIENT. The CV writer's job is to reword, reorganize, emphasize, and present information in the best possible light. This is NORMAL and EXPECTED.

ALLOWED (do NOT flag these):
- Rewording, rephrasing, and using stronger/more executive language
- Reorganizing sections and reordering bullet points
- Summarizing or combining related experiences
- Inferring closely related skills from context (e.g., if someone managed cloud migrations, listing "Cloud Strategy" is reasonable)
- Rounding or approximating numbers (e.g., "~50 people" → "50+ professionals")
- Adding section headings or structural elements
- Emphasizing certain achievements over others
- Using industry-standard terminology to describe existing experience

ONLY flag issues where:
- Entirely fabricated skills/technologies are added with NO basis in any source material
- Job titles or company names are materially changed (minor formatting is fine)
- Employment dates are significantly altered
- Completely new work experiences or qualifications are invented from scratch
- Achievements contain specific fabricated metrics (e.g., inventing "$5M savings" when no financial figures exist in the source)

Respond with a JSON object containing:
- "valid": true if no issues found, false otherwise
- "issues": array of strings describing each issue found (empty if valid)

Example responses:
{"valid": true, "issues": []}
{"valid": false, "issues": ["Added 'Kubernetes' skill not in any source", "Changed job title from 'Developer' to 'Senior Developer'"]}"""


def create_validator_agent() -> ChatAgent:
    """Create the validator agent."""
    return get_chat_client().create_agent(
        name="Validator",
        instructions=VALIDATOR_INSTRUCTIONS,
    )


# Lazy-loaded singleton
_agent: ChatAgent | None = None


def get_validator_agent() -> ChatAgent:
    """Get the validator agent (lazy loaded)."""
    global _agent
    if _agent is None:
        _agent = create_validator_agent()
    return _agent


def parse_validation_result(result: str | ValidationResult) -> ValidationResult:
    """Parse the validation result from the agent."""
    if isinstance(result, ValidationResult):
        return result

    text = result.strip()

    # Try to extract JSON from markdown code block anywhere in the text
    code_block_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
    if code_block_match:
        try:
            data = json.loads(code_block_match.group(1).strip())
            return ValidationResult(**data)
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

    # Try to parse the whole text as JSON
    try:
        data = json.loads(text)
        return ValidationResult(**data)
    except (json.JSONDecodeError, TypeError, ValueError):
        pass

    # Try to find a JSON object anywhere in the text
    json_match = re.search(r"\{[^{}]*\"valid\"\s*:\s*(true|false)[^{}]*\}", text)
    if json_match:
        try:
            data = json.loads(json_match.group(0))
            return ValidationResult(**data)
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

    # If all parsing fails, assume there are issues
    return ValidationResult(valid=False, issues=[f"Failed to parse validation result: {result}"])
