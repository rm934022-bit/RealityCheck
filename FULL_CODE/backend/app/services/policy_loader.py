"""Official Saffron Retail Group policy.md parser preserving exact IDs, text, and cross-references."""

from __future__ import annotations

import re
from pathlib import Path

from app.core.exceptions import DatasetValidationError
from app.schemas.policy import PolicyDocument, PolicySection
from app.services.catalogue_loader import compute_file_sha256

_DOC_TITLE_RE = re.compile(r"^#\s+(.+?)\s*$")
_PARENT_HEADING_RE = re.compile(r"^##\s+(\d+)\.\s+(.+?)\s*$")
_SUB_HEADING_RE = re.compile(r"^###\s+(\d+\.\d+)\s+(.+?)\s*$")
_VERSION_RE = re.compile(r"Policy version effective\s+\*\*(.+?)\*\*", re.IGNORECASE)
_SECTION_REF_RE = re.compile(r"\bSection\s+(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_RUPEE_AMOUNT_RE = re.compile(r"₹\s?([0-9][0-9,]*)")


class PolicyLoader:
    """Parser for official policy.md without renumbering or summarizing any section."""

    def load(self, policy_path: Path) -> PolicyDocument:
        if not policy_path.is_file():
            raise DatasetValidationError(
                f"Policy file not found: {policy_path}",
                details={"path": str(policy_path)},
            )
        try:
            raw_text = policy_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise DatasetValidationError(
                f"Policy file is not valid UTF-8: {policy_path}",
                details={"error": str(exc)},
            ) from exc

        sha256 = compute_file_sha256(policy_path)
        source_name = policy_path.name
        lines = raw_text.splitlines()

        document_title = ""
        preamble_lines: list[str] = []
        raw_blocks: list[dict] = []
        current_block: dict | None = None
        current_parent_id: str | None = None

        for line_num, line in enumerate(lines, start=1):
            doc_match = _DOC_TITLE_RE.match(line)
            if doc_match and not document_title and current_block is None:
                document_title = doc_match.group(1)
                continue

            parent_match = _PARENT_HEADING_RE.match(line)
            if parent_match:
                if current_block is not None:
                    raw_blocks.append(current_block)
                sec_id = parent_match.group(1)
                sec_title = parent_match.group(2)
                current_parent_id = sec_id
                current_block = {
                    "section_id": sec_id,
                    "parent_section_id": None,
                    "is_parent": True,
                    "title": sec_title,
                    "heading_markdown": line,
                    "body_lines": [],
                    "line_num": line_num,
                }
                continue

            sub_match = _SUB_HEADING_RE.match(line)
            if sub_match:
                if current_block is not None:
                    raw_blocks.append(current_block)
                sec_id = sub_match.group(1)
                sec_title = sub_match.group(2)
                expected_parent = sec_id.split(".")[0]
                if current_parent_id != expected_parent:
                    raise DatasetValidationError(
                        f"Subsection {sec_id} at line {line_num} does not appear under parent section {expected_parent}.",
                        details={"section_id": sec_id, "current_parent": current_parent_id},
                    )
                current_block = {
                    "section_id": sec_id,
                    "parent_section_id": expected_parent,
                    "is_parent": False,
                    "title": sec_title,
                    "heading_markdown": line,
                    "body_lines": [],
                    "line_num": line_num,
                }
                continue

            if line.startswith("## ") or line.startswith("### "):
                raise DatasetValidationError(
                    f"Unrecognized policy heading format at line {line_num}: {line!r}",
                    details={"line": line_num, "heading": line},
                )

            if current_block is None:
                preamble_lines.append(line)
            else:
                current_block["body_lines"].append(line)

        if current_block is not None:
            raw_blocks.append(current_block)

        if not document_title:
            raise DatasetValidationError("Policy document is missing top-level '# ' title.")
        if not raw_blocks:
            raise DatasetValidationError("Policy document contains no sections.")

        preamble_text = "\n".join(preamble_lines).strip()
        version_match = _VERSION_RE.search(preamble_text)
        policy_version = version_match.group(1).strip() if version_match else "unspecified"

        sections: list[PolicySection] = []
        seen_ids: set[str] = set()
        parent_children_markdown: dict[str, list[str]] = {}

        # First pass: validate uniqueness and collect subsection blocks per parent so parent full_markdown is complete
        for blk in raw_blocks:
            sid = blk["section_id"]
            if sid in seen_ids:
                raise DatasetValidationError(
                    f"Duplicate policy section ID {sid!r} in {source_name}.",
                    details={"section_id": sid},
                )
            seen_ids.add(sid)
            body_text = "\n".join(blk["body_lines"]).strip()
            blk["body_text"] = body_text
            if not blk["is_parent"]:
                if not body_text:
                    raise DatasetValidationError(
                        f"Policy subsection {sid!r} has empty body text.",
                        details={"section_id": sid},
                    )
                sub_full = f"{blk['heading_markdown']}\n{body_text}"
                parent_children_markdown.setdefault(blk["parent_section_id"], []).append(sub_full)

        # Second pass: construct immutable PolicySection models in original document order
        for order_idx, blk in enumerate(raw_blocks, start=1):
            sid = blk["section_id"]
            body_text = blk["body_text"]
            if blk["is_parent"]:
                parts = [blk["heading_markdown"]]
                if body_text:
                    parts.append(body_text)
                parts.extend(parent_children_markdown.get(sid, []))
                full_markdown = "\n\n".join(parts)
                search_scope = body_text if body_text else "\n".join(parent_children_markdown.get(sid, []))
            else:
                full_markdown = f"{blk['heading_markdown']}\n{body_text}"
                search_scope = body_text

            refs = list(
                dict.fromkeys(
                    ref for ref in _SECTION_REF_RE.findall(search_scope) if ref != sid
                )
            )
            amounts = sorted(
                {int(m.group(1).replace(",", "")) for m in _RUPEE_AMOUNT_RE.finditer(search_scope)}
            )

            sections.append(
                PolicySection(
                    section_id=sid,
                    parent_section_id=blk["parent_section_id"],
                    is_parent=blk["is_parent"],
                    title=blk["title"],
                    heading_markdown=blk["heading_markdown"],
                    body_text=body_text,
                    full_markdown=full_markdown,
                    referenced_sections=refs,
                    mentioned_rupee_amounts=amounts,
                    policy_version=policy_version,
                    source_file=source_name,
                    display_order=order_idx,
                )
            )

        parent_count = sum(1 for s in sections if s.is_parent)
        sub_count = sum(1 for s in sections if not s.is_parent)

        return PolicyDocument(
            document_title=document_title,
            preamble_text=preamble_text,
            policy_version=policy_version,
            source_file=source_name,
            source_sha256=sha256,
            sections=sections,
            parent_section_count=parent_count,
            subsection_count=sub_count,
        )
