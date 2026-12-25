"""Authenticated HTTP interface for CropAdvisor's existing services."""
import json
from typing import Annotated, Literal
from fastapi import Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from chat_repository import (create_conversation, list_conversations, rename_conversation,
                             delete_conversation, get_conversation)
from chat_service import answer_chat_question
from chat_turn_guard import ChatTurnConflict
from database import get_connection
from weather_gateway import search_locations
from weather_advisory import GATEWAY
from report_service import prepare_report
from safe_fallback import get_safe_fallback, get_emergency_response
from security_middleware import limit_owner

Language = Literal['en', 'ta', 'kn']
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]
RequestID = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9_-]{1,128}$')]
ChatID = Annotated[str, Path(min_length=1, max_length=128)]
MessageID = Annotated[int, Path(gt=0, le=9223372036854775807)]

class Body(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)

class Location(Body):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    confirmed: bool

class SavedLocation(Location):
    selection_token: str | None = Field(
        default=None, max_length=2048
    )


class NewChat(Body):
    title: Title = 'New Chat'

class RenameChat(Body):
    title: Title

class NewMessage(Body):
    question: Question
    request_id: RequestID
    language: Language
    location: Location | None = None

# Static notices, not model-generated treatments. Offline engine is a separate integration.
NOTICES = {
    'unrelated': {
        'en': 'I can help with farming questions. Please ask about your crop or field.',
        'ta': 'நான் விவசாயம் தொடர்பான கேள்விகளுக்கு உதவ முடியும். உங்கள் பயிர் அல்லது வயலைப் பற்றிக் கேளுங்கள்.',
        'kn': 'ನಾನು ಕೃಷಿಗೆ ಸಂಬಂಧಿಸಿದ ಪ್ರಶ್ನೆಗಳಿಗೆ ಸಹಾಯ ಮಾಡಬಹುದು. ನಿಮ್ಮ ಬೆಳೆ ಅಥವಾ ಹೊಲದ ಬಗ್ಗೆ ಕೇಳಿ.'},
    'clarification_required': {
        'en': 'Please tell me which crop is affected and what symptoms you see.',
        'ta': 'எந்தப் பயிர் பாதிக்கப்பட்டுள்ளது, என்ன அறிகுறிகள் உள்ளன என்று கூறுங்கள்.',
        'kn': 'ಯಾವ ಬೆಳೆ ಬಾಧಿತವಾಗಿದೆ ಮತ್ತು ಯಾವ ಲಕ್ಷಣಗಳು ಕಾಣುತ್ತಿವೆ ಎಂದು ತಿಳಿಸಿ.'},
    'fallback_required': {
        'en': 'The online advisor is unavailable. Please try again later or consult a local agricultural expert.',
        'ta': 'இணைய ஆலோசனை தற்போது கிடைக்கவில்லை. பின்னர் முயற்சி செய்யவும் அல்லது உள்ளூர் வேளாண் நிபுணரை அணுகவும்.',
        'kn': 'ಆನ್‌ಲೈನ್ ಸಲಹೆ ಈಗ ಲಭ್ಯವಿಲ್ಲ. ನಂತರ ಪ್ರಯತ್ನಿಸಿ ಅಥವಾ ಸ್ಥಳೀಯ ಕೃಷಿ ತಜ್ಞರನ್ನು ಸಂಪರ್ಕಿಸಿ.'}
}


def register_advisory_routes(app, require_user, require_origin, db_path=None):

    from location_repository import (
        LocationTokens, get_location, save_location, clear_location
    )

    location_tokens = LocationTokens()
    def authenticated(request: Request, response: Response):
        response.headers['Cache-Control'] = 'private, no-store'
        owner = require_user(request)['user_id']
        limit_owner(request, owner)
        return owner

    def mutation(request: Request, response: Response):
        owner = authenticated(request, response)
        require_origin(request)
        return owner

    def missing():
        return HTTPException(404, 'Resource not found', headers={'Cache-Control':'no-store'})

    @app.get('/chats')
    def chats(
        cursor: Annotated[str | None, Query(max_length=512)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        owner=Depends(authenticated)
    ):
        from chat_list_repository import list_chat_page

        try:
            return list_chat_page(
                owner,
                cursor=cursor,
                limit=limit,
                db_path=db_path
            )

        except ValueError:
            raise HTTPException(
                422, 'Invalid conversation cursor'
            ) from None

    @app.post('/chats', status_code=201)
    def new_chat(body: NewChat, owner=Depends(mutation)):
        return create_conversation(owner, body.title, db_path=db_path)

    @app.get('/chats/{conversation_id}')
    def chat_details(
        conversation_id: ChatID,
        owner=Depends(authenticated)
    ):
        conversation = get_conversation(
            owner, conversation_id, db_path=db_path
        )

        if conversation is None:
            raise missing()

        return {
            key: conversation[key]
            for key in (
                'conversation_id', 'title',
                'created_at', 'updated_at'
            )
        }

    @app.patch('/chats/{conversation_id}')
    def rename(conversation_id: ChatID, body: RenameChat, owner=Depends(mutation)):
        try:
            return rename_conversation(owner, conversation_id, body.title, db_path=db_path)
        except PermissionError:
            raise missing() from None

    @app.delete('/chats/{conversation_id}')
    def remove(conversation_id: ChatID, owner=Depends(mutation)):
        try:
            delete_conversation(owner, conversation_id, db_path=db_path)
        except PermissionError:
            raise missing() from None
        return {'status': 'deleted'}

    @app.get('/chats/{conversation_id}/messages')
    def history(conversation_id: ChatID,
                after: Annotated[int, Query(ge=0, le=9223372036854775807)] = 0,
                limit: Annotated[int, Query(ge=1, le=100)] = 50,
                owner=Depends(authenticated)):
        # Check ownership and read messages within one read transaction.
        with get_connection(db_path) as conn:
            conn.execute('BEGIN')
            if not conn.execute('SELECT 1 FROM conversations WHERE conversation_id=? AND user_id=?',
                                (conversation_id, owner)).fetchone():
                raise missing()
            rows = conn.execute('''SELECT m.message_id,m.role,m.content,m.language,m.intent,m.created_at,
                a.advice,a.follow_up_question,a.sources_json,
                CASE WHEN a.assistant_message_id IS NULL THEN 0 ELSE 1 END AS report_eligible,
                CASE WHEN r.message_id IS NULL THEN 0 ELSE 1 END AS report_ready
                FROM messages m LEFT JOIN advisory_context a ON a.assistant_message_id=m.message_id
                LEFT JOIN reports r ON r.message_id=m.message_id
                WHERE m.conversation_id=? AND m.message_id>? ORDER BY m.message_id LIMIT ?''',
                (conversation_id, after, limit+1)).fetchall()
        messages = [dict(r) for r in rows[:limit]]
        for m in messages:
            m['report_eligible'] = bool(m['report_eligible'])
            m['report_ready'] = bool(m['report_ready'])
            advice = m.pop('advice')
            follow_up = m.pop('follow_up_question')
            raw_sources = m.pop('sources_json')

            if advice is not None:
                metadata_valid = True

                try:
                    sources = json.loads(raw_sources)

                    if not isinstance(sources, list):
                        raise ValueError()

                    if not all(
                        isinstance(source, dict)
                        for source in sources
                    ):
                        raise ValueError()

                    allowed_fields = (
                        'entry_id', 'source_name',
                        'source_url', 'source_attribution',
                        'review_status', 'last_verified'
                    )

                    sources = [
                        {
                            key: source[key]
                            for key in allowed_fields
                            if isinstance(source.get(key), str)
                        }
                        for source in sources
                    ]

                except (ValueError, TypeError):
                    sources = []
                    metadata_valid = False

                m['answer'] = {
                    'advice': advice,
                    'follow_up_question': follow_up,
                    'language': m['language'],
                    'intent': m['intent'],
                    'sources': sources
                }

                if not metadata_valid:
                    m['source_metadata_unavailable'] = True

        return {'messages': messages, 'next_after': messages[-1]['message_id'] if len(rows)>limit else None}


    @app.get('/chats/{conversation_id}/history')
    def complete_history(
        conversation_id: ChatID,
        cursor: Annotated[str | None, Query(max_length=512)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        owner=Depends(authenticated)
    ):
        from history_repository import get_history

        try:
            return get_history(
                owner,
                conversation_id,
                cursor=cursor,
                limit=limit,
                db_path=db_path
            )

        except PermissionError:
            raise missing() from None

        except ValueError:
            raise HTTPException(
                422, 'Invalid history cursor'
            ) from None

    @app.post('/chats/{conversation_id}/messages')
    def submit(conversation_id: ChatID, body: NewMessage, owner=Depends(mutation)):
        try:
            result = answer_chat_question(owner, conversation_id, body.question, db_path=db_path,
                request_id=body.request_id, selected_language=body.language,
                location=body.location.model_dump() if body.location else None)
        except PermissionError:
            raise missing() from None
        except ChatTurnConflict:
            raise HTTPException(409, 'Conversation changed or request ID reused; reload before retrying') from None
        except ValueError:
            raise HTTPException(422, 'Invalid submission') from None
        # Never return the internal classifier result or model request metadata to clients.
        fields = ('status','response_kind','routing_status','weather_status','guidance_mode',
                  'replayed','temporary_failure','message_id','report_eligible',
                  'messages_saved','speech_text','weather','weather_text')
        out = {k:result[k] for k in fields if k in result}
        out['request_id'], out['language'] = body.request_id, body.language
        answer = result.get('answer', {})
        if result.get('status') in ('success', 'already_completed') and answer:
            out['answer'] = {k:answer[k] for k in ('advice','follow_up_question','language','intent','guidance_mode','sources') if k in answer}
            if 'guidance_mode' not in out and 'guidance_mode' in answer:
                out['guidance_mode'] = answer['guidance_mode']
        elif result.get('response_kind') == 'emergency_medical':
            out['emergency_response'] = result.get('emergency_response') or get_emergency_response(body.language)
            out['speech_text'] = out['emergency_response']['advice'] + ' ' + out['emergency_response']['follow_up_question']
        elif result.get('response_kind') == 'safety_fallback':
            out['safe_response'] = get_safe_fallback(body.language)
            out['speech_text'] = out['safe_response']['advice'] + ' ' + out['safe_response']['follow_up_question']
        elif result.get('status') != 'already_completed' and not out.get('speech_text'):
            route = result.get('routing_status')
            if route == 'ambiguous':
                route = 'clarification_required'
            elif route == 'no_knowledge':
                route = 'fallback_required'
            out['speech_text'] = NOTICES.get(route, NOTICES['fallback_required'])[body.language]
        return out


    @app.get('/chats/{conversation_id}/location')
    def read_farm_location(
        conversation_id: ChatID,
        owner=Depends(authenticated)
    ):

        try:
            return {
                "location": get_location(
                    owner, conversation_id, db_path=db_path
                )
            }

        except PermissionError:
            raise missing() from None

    @app.patch('/chats/{conversation_id}/location')
    def confirm_farm_location(
        conversation_id: ChatID,
        body: SavedLocation,
        owner=Depends(mutation)
    ):

        try:

            label = None

            if body.selection_token is not None:

                label = location_tokens.verify(
                    owner,
                    body.selection_token,
                    body.latitude,
                    body.longitude
                )

            location = save_location(
                owner, conversation_id,
                body.latitude, body.longitude,
                confirmed=body.confirmed,
                label=label,
                db_path=db_path
            )

        except PermissionError:
            raise missing() from None

        except ValueError:
            raise HTTPException(
                422, "Invalid or unconfirmed farm location"
            ) from None

        GATEWAY.clear_owner(owner)

        return {"location": location}

    @app.delete('/chats/{conversation_id}/location')
    def remove_farm_location(
        conversation_id: ChatID,
        owner=Depends(mutation)
    ):

        try:
            clear_location(
                owner, conversation_id, db_path=db_path
            )

        except PermissionError:
            raise missing() from None

        GATEWAY.clear_owner(owner)

        return {"status": "cleared"}


    @app.get('/knowledge')
    def offline_knowledge(owner=Depends(authenticated)):

        from knowledge_export import build_knowledge_bundle

        try:
            return build_knowledge_bundle()

        except (OSError, ValueError, TypeError):

            raise HTTPException(
                503,
                "Offline knowledge temporarily unavailable",
                headers={"Cache-Control": "no-store"}
            ) from None

    @app.get('/locations/search')
    def locations(q: Annotated[str, Query(min_length=2, max_length=120)],
                  language: Language='en', owner=Depends(authenticated)):
        if len(q.strip()) < 2:
            raise HTTPException(422, 'Invalid location search')
        result = search_locations(q, language)

        for candidate in result.get("candidates", []):

            try:
                token = location_tokens.issue(owner, candidate)

                if token is not None:
                    candidate["selection_token"] = token

            except (ValueError, TypeError, KeyError):
                continue

        return result

    @app.post('/weather')
    def weather(body: Location, owner=Depends(mutation)):
        return GATEWAY.get(owner, body.model_dump())

    @app.post('/reports/{message_id}')
    def report(message_id: MessageID, owner=Depends(mutation)):
        result = prepare_report(owner, message_id, db_path=db_path)
        if result['status'] == 'not_found':
            raise missing()
        if result['status'] == 'report_unavailable':
            raise HTTPException(503, 'Report temporarily unavailable')
        return result
