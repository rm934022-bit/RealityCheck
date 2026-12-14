"""Official Saffron Retail Group store policy schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class PolicySection(BaseModel):
    """Exact parsed section or subsection from policy.md without renumbering or summarization."""

    model_config = ConfigDict(extra="forbid")

    section_id: str
    parent_section_id: str | None = None
    is_parent: bool
    title: str
    heading_markdown: str
    body_text: str
    full_markdown: str
    referenced_sections: list[str] = Field(default_factory=list)
    mentioned_rupee_amounts: list[int] = Field(default_factory=list)
    policy_version: str
    source_file: str
    display_order: int


class PolicyDocument(BaseModel):
    """Complete structured representation of policy.md."""

    model_config = ConfigDict(extra="forbid")

    document_title: str
    preamble_text: str
    policy_version: str
    source_file: str
    source_sha256: str
    sections: list[PolicySection]
    parent_section_count: int
    subsection_count: int
