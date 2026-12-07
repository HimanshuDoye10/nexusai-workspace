"""Multi-agent chat endpoint."""

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.errors import PyMongoError

from app.agents.orchestrator import AgentExecutionError, ChatService
from app.api.deps import get_chat_service, get_current_user
from app.core.security import AuthenticatedUser
from app.models.schemas import QueryRequest, QueryResponse

chat_router = APIRouter(tags=["Agent Chat"])


@chat_router.post("/query", response_model=QueryResponse)
async def query_agents(
    payload: QueryRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> QueryResponse:
    """Send a message to the agents. They act with the signed-in user's permissions."""
    try:
        result = await chat_service.chat(
            current_user,
            payload.message,
            [(turn.role, turn.content) for turn in payload.history],
        )
    except AgentExecutionError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except ValueError as exc:
        unavailable = "GOOGLE_API_KEY" in str(exc) or "MONGO_URI" in str(exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE if unavailable else status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except PyMongoError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="The database is unavailable."
        ) from exc
    return QueryResponse(**vars(result))
