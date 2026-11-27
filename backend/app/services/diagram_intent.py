"""Decide whether a user message explicitly asks for a diagram, and hold the
instructions that are appended to the system prompt only in that case.

Nothing here contains textbook facts. The instructions tell the model to take
every protocol detail from the retrieved textbook passages only.
"""
import re

_ASKS = re.compile(
    r"\b(diagrams?|flow\s*-?\s*charts?|mermaid|visual process|"
    r"visuali[sz]e\s+(?:the\s+|this\s+|a\s+)?(?:process|flow|stack|architecture|protocol|handshake)|"
    r"visuali[sz]ation of)\b",
    re.IGNORECASE,
)
_NEGATED = re.compile(
    r"\b(?:no|without|skip|don'?t\s+(?:show|draw|include|add|need)|do\s+not\s+(?:show|draw|include|add))\s+"
    r"(?:\w+\s+){0,2}?(?:diagrams?|flow\s*-?\s*charts?)\b",
    re.IGNORECASE,
)


def wants_diagram(question: str) -> bool:
    """True only when the user explicitly asks for a diagram / flowchart / visual process."""
    if not question:
        return False
    if _NEGATED.search(question):
        return False
    return bool(_ASKS.search(question))


DIAGRAM_INSTRUCTIONS = """
DIAGRAM REQUEST
The user asked for a diagram. Answer in this order:
1. A short, simple explanation in plain text.
2. ONE diagram in a fenced code block whose language tag is exactly: mermaid
3. A brief explanation of what the diagram shows.

Grounding rules (most important):
- Draw only components, relationships and field names that appear in the retrieved textbook passages above.
  If a protocol, message or field is not in those passages, leave it out. Never fill gaps from memory.
- Do not include the Heartbeat Protocol unless the retrieved passages cover it and it is relevant to the question.
- State which TLS version the textbook passage describes. Do not present a record format from an older
  version as applying to every TLS version.
- TLS sits above TCP and below the application protocols (such as HTTP, FTP, SMTP). It does not replace TCP.
- TLS protects application data in transit. Do not label every message in the diagram as encrypted.
- If the passages are not enough for a correct diagram, say so in text instead of guessing.

Mermaid rules:
- First line is "flowchart TD", "flowchart LR" or "sequenceDiagram". No other diagram types.
- For stack or architecture diagrams use flowchart with subgraph blocks.
- Short node IDs (A, B, rec, tcp) with the readable text in the label: A[Label text].
- Wrap any label containing parentheses, commas, colons or quotes in double quotes.
- No HTML tags, markdown, or emoji inside the diagram. Only Mermaid syntax inside the fenced block.
""".strip()


def build_system_prompt(base_prompt: str, question: str) -> str:
    """Append the diagram instructions to your existing system prompt only when asked."""
    return base_prompt + "\n\n" + DIAGRAM_INSTRUCTIONS if wants_diagram(question) else base_prompt