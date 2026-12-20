"""Server-side weather and approved-advice handoff; no coordinates in AI or reports."""
import json
from weather_gateway import WeatherGateway, weather_facts, tomorrow_voice
from report_context import WeatherSnapshot
from database import get_connection

GATEWAY = WeatherGateway()

NOTICE = {
    'en': 'Please confirm your farm location before requesting weather advice.',
    'ta': 'வானிலை ஆலோசனைக்கு முன் உங்கள் வயலின் இருப்பிடத்தை உறுதிப்படுத்தவும்.',
    'kn': 'ಹವಾಮಾನ ಸಲಹೆ ಪಡೆಯುವ ಮೊದಲು ನಿಮ್ಮ ಹೊಲದ ಸ್ಥಳವನ್ನು ಖಚಿತಪಡಿಸಿ.'
}

def load_weather(user_id, prepared, location):
    if prepared['status'] not in ('matched', 'no_knowledge', 'weather_required'):
        return 'not_requested', None, None
    if location is None and prepared['status'] != 'weather_required':
        return 'not_requested', None, None
    bundle = GATEWAY.get(user_id, location)
    facts = weather_facts(bundle)
    status = 'success' if facts is not None else bundle['status']
    if status == 'success' and facts is None:
        status = 'weather_unavailable'
    return status, facts, bundle



def weather_speech(facts, language):

    from weather_language import weather_summary

    return weather_summary(facts, language)


def report_weather(facts, *, location_label=None):
    if facts is None:
        return None
    day = facts['tomorrow']
    week = facts['recent_week']
    return WeatherSnapshot.model_validate({
        'location': location_label or 'Confirmed farm location',
        'timezone': facts['timezone'],
        'retrieved_at': facts['retrieved_at'],
        'forecast_date': day['date'],
        'minimum_temperature': day['minimum_temperature_c'],
        'maximum_temperature': day['maximum_temperature_c'],
        'max_hourly_rain_probability': day['maximum_hourly_precipitation_probability'],
        'forecast_rainfall_mm': day['rainfall_mm'],
        'past_7_day_rainfall_mm': week['total_rainfall_mm'],
        'past_7_day_average_max_temperature': week['average_maximum_temperature_c']
    }).model_dump(mode='json')


def save_advisory_context(conn, assistant_id, user_message_id, answer, facts, *, location_label=None):
    # Called only inside the same transaction that saves both messages.
    def encode(value):
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    snapshot = report_weather(facts, location_label=location_label)
    conn.execute('''INSERT INTO advisory_context
        (assistant_message_id, user_message_id, advice, follow_up_question,
         sources_json, weather_json, weather_facts_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)''', (
        assistant_id, user_message_id, answer['advice'], answer['follow_up_question'],
        encode(answer.get('sources', [])), encode(snapshot) if snapshot is not None else None,
        encode(facts) if facts is not None else None))


def get_advisory_context(user_id, message_id, *, db_path=None):
    with get_connection(db_path) as conn:
        row = conn.execute('''SELECT a.*, u.content AS question, m.language
            FROM advisory_context a
            JOIN messages m ON m.message_id = a.assistant_message_id
            JOIN messages u ON u.message_id = a.user_message_id AND u.conversation_id = m.conversation_id
            JOIN conversations c ON c.conversation_id = m.conversation_id
            WHERE a.assistant_message_id = ? AND c.user_id = ?
              AND m.role = 'assistant' AND u.role = 'user' ''', (message_id, user_id)).fetchone()
        if row is None:
            return None
        data = dict(row)
        for key in ('sources', 'weather', 'weather_facts'):
            raw = data.pop(key + '_json')
            data[key] = json.loads(raw) if raw is not None else None
        return data
