"""Project knowledge and rule packs (F26, ADR D-037, CONTRACTS C20).

Uploaded text is reference material, not instructions: search returns quoted passages with citations, never generated
text, and nothing here feeds a prompt. Rule packs hold limits chosen by the project's owners; checks against them are
configured checks, not compliance.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from backend.app.api.deps import DEFAULT_PAGE, Cursor, IdempotencyKey, Knowledge, Limit
from backend.app.api.v1.schemas import KnowledgeSearch
from backend.app.services.drawings import read_body
from engineering.rule_packs import MAX_PACK_BYTES
from knowledge_engine.loaders import MAX_BYTES

router = APIRouter(prefix="/projects/{project_id}", tags=["Knowledge"])
FILENAME = Annotated[
    str,
    Query(
        max_length=200, description="A label only; the file type comes from its bytes."
    ),
]


async def _body(request: Request, limit: int, what: str) -> bytes:
    length = request.headers.get("content-length")
    return await read_body(
        request.stream(),
        int(length) if length and length.isdigit() else None,
        limit,
        what,
    )


def _replay(response: Response, replayed: bool) -> None:
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"


@router.post("/knowledge", status_code=201)
async def add_knowledge(
    project_id: str,
    request: Request,
    response: Response,
    knowledge: Knowledge,
    filename: FILENAME = "document",
    wait: Annotated[
        bool,
        Query(
            description="`false`: store the file, index it in a job and answer 202 at once."
        ),
    ] = True,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Upload a reference file as the raw body (PDF, DOCX, Markdown or plain text, up to 20 MiB). It is read by code
    in an isolated process, cut into passages and indexed for this project only. A file that cannot be read is
    `INVALID_PARAMETERS` with `details.reason`; the same file twice is `CONFLICT`.

    With `wait=false` the answer is 202 `{document_id, job_id, status: "indexing"}`: watch the job, then list the documents.
    A wrong type, a duplicate and one document too many are still refused at once; when indexing fails, the job says why
    and nothing is kept."""
    data = await _body(request, MAX_BYTES, "file")
    if not wait:
        response.status_code = 202
    view, replayed = await run_in_threadpool(
        knowledge.add_once if wait else knowledge.start_add,
        project_id,
        filename,
        data,
        idempotency_key,
    )
    _replay(response, replayed)
    return view


@router.get("/knowledge")
def list_knowledge(
    project_id: str,
    knowledge: Knowledge,
    limit: Limit = DEFAULT_PAGE,
    cursor: Cursor = None,
) -> dict[str, Any]:
    """The documents of the project. `indexing` lists uploads that are still being indexed."""
    # Keep this order. An upload first saves its document and then ends its job, so an upload that is not running any
    # more at the first read is among the documents at the second. The other way round it could be in neither list.
    indexing = knowledge.indexing(project_id)
    page = knowledge.list(project_id, limit, cursor)
    return {**page.model_dump(), "indexing": indexing}


@router.post("/knowledge/search")
async def search_knowledge(
    project_id: str, body: KnowledgeSearch, knowledge: Knowledge
) -> dict[str, Any]:
    """The passages of this project's documents most like the query, best first, each with its citation. Extractive:
    no text is generated. The passages are reference text, not verified requirements."""
    return await run_in_threadpool(knowledge.search, project_id, body.query, body.k)


@router.get("/knowledge/{document_id}")
def get_knowledge(
    project_id: str, document_id: str, knowledge: Knowledge
) -> dict[str, Any]:
    return knowledge.get(project_id, document_id)


@router.get("/knowledge/{document_id}/chunks")
def knowledge_chunks(
    project_id: str,
    document_id: str,
    knowledge: Knowledge,
    limit: Limit = DEFAULT_PAGE,
    cursor: Cursor = None,
) -> dict[str, Any]:
    """The stored passages of a document in order, for review. `cursor` is the last `ordinal` returned."""
    return knowledge.chunks(project_id, document_id, limit, cursor)


@router.delete("/knowledge/{document_id}")
def delete_knowledge(
    project_id: str, document_id: str, knowledge: Knowledge
) -> dict[str, Any]:
    return knowledge.delete(project_id, document_id)


@router.post("/rule-packs", status_code=201, tags=["Rule packs"])
async def add_rule_pack(
    project_id: str,
    request: Request,
    response: Response,
    knowledge: Knowledge,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Upload a rule pack as the raw YAML body (up to 64 KiB). The format is closed: a fixed list of checks with limits
    that carry units; anything else is `INVALID_PARAMETERS` and nothing is stored. A new version of a pack id must have
    a higher `version` and replaces the active one."""
    data = await _body(request, MAX_PACK_BYTES, "rule pack")
    view, replayed = await run_in_threadpool(
        knowledge.add_rule_pack_once, project_id, data, idempotency_key
    )
    _replay(response, replayed)
    return view


@router.get("/rule-packs", tags=["Rule packs"])
def list_rule_packs(
    project_id: str, knowledge: Knowledge, active_only: bool = False
) -> dict[str, Any]:
    return {
        "items": knowledge.list_rule_packs(project_id, active_only),
        "next_cursor": None,
    }


@router.post("/rule-packs/{rule_pack_id}/deactivate", tags=["Rule packs"])
def deactivate_rule_pack(
    project_id: str, rule_pack_id: str, knowledge: Knowledge
) -> dict[str, Any]:
    return knowledge.deactivate_rule_pack(project_id, rule_pack_id)
