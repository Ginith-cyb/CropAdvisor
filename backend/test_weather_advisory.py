import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from database import initialize_database, get_connection
from chat_service import answer_chat_question
from weather_advisory import get_advisory_context


def fixture():
    now = datetime.now(timezone.utc)
    from datetime import timedelta
    day = (now + timedelta(hours=5, minutes=30)).date()
    t = {'date': str(day), 'minimum_temperature_c': 18, 'maximum_temperature_c': 30,
         'rainfall_mm': 0, 'maximum_hourly_precipitation_probability': 0}
    tomorrow = {**t, 'date': str(day + timedelta(days=1))}
    recent = {'start_date': str(day-timedelta(days=7)), 'end_date': str(day-timedelta(days=1)),
              'total_rainfall_mm': 0, 'average_maximum_temperature_c': 30}
    earlier = {**recent, 'start_date': str(day-timedelta(days=14)), 'end_date': str(day-timedelta(days=8)),
               'average_maximum_temperature_c': 29}
    return {'status':'success', 'delivery_mode':'live_retrieval', 'source':'Open-Meteo',
            'timezone':'Asia/Kolkata', 'utc_offset_seconds':19800,
            'retrieved_at':now.isoformat(), 'reference_date':str(day), 'current':{},
            'previous_week':earlier, 'recent_week':recent, 'week_over_week':{'average_max_temperature_change_c':1},
            'today':t, 'tomorrow':tomorrow, 'forecast_days':[t,tomorrow],
            'hourly_next_24':[], 'hourly_status':'unavailable', 'limitations':[],
            'latitude':12.3, 'longitude':76.6}


class AdvisoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name)/'test.db'
        initialize_database(self.db)
        with get_connection(self.db) as c:
            c.executemany('INSERT INTO users(user_id,google_sub) VALUES (?,?)', [('a','a'),('b','b')])
            c.execute('INSERT INTO conversations(conversation_id,user_id) VALUES (?,?)',('chat','a'))
        self.prepared = {'status':'weather_required','intent':'weather','language':'en',
                         'question':'Will it rain tomorrow?', 'resolved_question':'Will it rain tomorrow?',
                         'history':[], 'classification':{'status':'success'}}
        self.answer = {'status':'success', 'advice':'Check field conditions before irrigating.',
                       'follow_up_question':'What crop are you growing?', 'language':'en','intent':'weather','sources':[]}
        self.loc = {'latitude':12.3,'longitude':76.6,'confirmed':True}
        self.bundle = fixture()

    def run_chat(self, *, location=None, answer=None, bundle=None, owner='a'):
        with patch('chat_service.prepare_chat_question', return_value=self.prepared), \
             patch('weather_advisory.GATEWAY.get', return_value=bundle or self.bundle) as gateway, \
             patch('chat_service.generate_answer', return_value=answer or self.answer) as generate:
            # Make skipped generation behave exactly as the original generator contract.
            generate.side_effect = lambda p: (answer or self.answer) if p['status']=='matched' else {
                'status':'generation_skipped','reason':p['status']}
            r = answer_chat_question(owner, 'chat', self.prepared['question'], db_path=self.db, location=location)
            return r, generate, gateway

    def test_weather_saved_and_owner_isolation(self):
        r, gen, _ = self.run_chat(location=self.loc)
        self.assertEqual(r['messages_saved'],2)
        self.assertIn('0 percent',r['speech_text'])
        self.assertNotIn('latitude',gen.call_args.args[0]['weather_facts'])
        self.assertEqual(r['routing_status'],'weather_required')
        saved = get_advisory_context('a',r['message_id'],db_path=self.db)
        self.assertEqual(saved['weather']['max_hourly_rain_probability'],0)
        self.assertEqual(saved['weather']['forecast_date'],self.bundle['tomorrow']['date'])
        self.assertEqual(saved['advice'],self.answer['advice'])
        self.assertIsNone(get_advisory_context('b',r['message_id'],db_path=self.db))
        with get_connection(self.db) as c:
            c.execute('DELETE FROM conversations WHERE conversation_id=?',('chat',))
            self.assertEqual(c.execute('SELECT count(*) FROM advisory_context').fetchone()[0],0)

    def test_unconfirmed(self):
        r, gen, _ = self.run_chat(bundle={'status':'location_confirmation_required'})
        self.assertEqual(r['messages_saved'],0)
        self.assertIn('confirm',r['speech_text'])
        self.assertNotIn('weather_facts',gen.call_args.args[0])
        self.assertFalse(r['report_eligible'])

    def test_cached_never_enters_ai(self):
        r, gen, _ = self.run_chat(location=self.loc,bundle={**self.bundle,'status':'cached_weather'})
        self.assertNotIn('weather_facts',gen.call_args.args[0])
        self.assertEqual(r['messages_saved'],0)
        self.assertFalse(r['report_eligible'])

    def test_blocked_advice_never_saved(self):
        r, _, _ = self.run_chat(location=self.loc,answer={'status':'generation_failed','error':'unsafe_answer','advice':'REJECTED'})
        self.assertNotIn('REJECTED',str(r))
        self.assertFalse(r['report_eligible'])
        with get_connection(self.db) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM advisory_context').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT count(*) FROM messages').fetchone()[0],0)

    def test_unrelated_owner_no_weather(self):
        with patch('chat_service.prepare_chat_question', return_value=self.prepared), patch('weather_advisory.GATEWAY.get') as get:
            with self.assertRaises(PermissionError):
                answer_chat_question('b','chat',self.prepared['question'],db_path=self.db,location=self.loc)
            get.assert_not_called()

    def test_old_no_location_call(self):
        self.prepared.update(status='matched',intent='crop_symptom',knowledge_context='',sources=[])
        self.answer['intent']='crop_symptom'
        r, _, gateway = self.run_chat()
        gateway.assert_not_called()
        self.assertTrue(r['report_eligible'])
        self.assertIsNone(get_advisory_context('a',r['message_id'],db_path=self.db)['weather'])

    def test_atomic_rollback(self):
        with get_connection(self.db) as c:
            c.execute("CREATE TRIGGER reject_context BEFORE INSERT ON advisory_context BEGIN SELECT RAISE(ABORT,'synthetic'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.run_chat(location=self.loc)
        with get_connection(self.db) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM messages').fetchone()[0],0)

class GeneratorWeatherTests(unittest.TestCase):
    def test_weather_facts_separate_and_numeric_rejection(self):
        import json
        import httpx
        from answer_generator import generate_answer
        from weather_gateway import weather_facts
        facts = weather_facts(fixture())
        prepared = {'status':'matched','language':'en','intent':'weather',
                    'question':'Weather tomorrow?', 'resolved_question':'Weather tomorrow?',
                    'knowledge_context':'','sources':[], 'history':[], 'weather_facts':facts}
        for advice, expected in [('Check actual field conditions.', 'success'),
                                 ('Tomorrow will reach 30 degrees Celsius.', 'generation_failed')]:
            response = httpx.Response(200, json={'candidates':[{'finishReason':'STOP','content':{'parts':[{
                'text':json.dumps({'advice':advice,'follow_up_question':'What crop are you growing?'})}]}}]})
            with patch('answer_generator.request_gemini',return_value=response) as call:
                result = generate_answer(prepared)
                payload = call.call_args.args[1]
                sent = json.loads(payload['contents'][0]['parts'][0]['text'])
                self.assertEqual(sent['weather_facts'],facts)
                self.assertNotIn('latitude',sent['weather_facts'])
                self.assertEqual(result['status'],expected)
                if expected=='generation_failed':
                    self.assertIn('safe_response',result)
                    self.assertNotIn('advice',result)

if __name__=='__main__':
    unittest.main(verbosity=2)
