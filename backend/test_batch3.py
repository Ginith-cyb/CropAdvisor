import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import create_app
from database import get_connection
from chat_repository import get_or_create_user
from chat_turn_guard import ChatTurnConflict

ORIGIN = 'http://localhost:5173'
REPORT = {'crop':'Tomato','problem_description':'Leaves are yellow.',
          'possible_causes':[], 'recommended_solutions':['Check field conditions.'],
          'maintenance_and_prevention':[], 'precautions':[], 'follow_up_question':'When did it begin?'}

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = Path(self.folder.name)/'api.db'
        # Mock only session verification; exercise actual routes, database and PDF renderer.
        p = patch('app.validate_session', side_effect=lambda token, **kw:
                  {'user_id':token,'name':'Test','email':None,'expires_at':9999999999} if token in ('a','b') else None)
        p.start(); self.addCleanup(p.stop)
        self.client = TestClient(create_app(db_path=self.db,frontend_origin=ORIGIN,secure_cookies=False))
        self.client.__enter__(); self.addCleanup(self.client.__exit__,None,None,None)
        with get_connection(self.db) as c:
            c.executemany('INSERT INTO users(user_id,google_sub) VALUES (?,?)',[('a','test-a'),('b','test-b')])
        self.client.cookies.set('cropadvisor_session','a')
        self.client.headers.update({'Origin':ORIGIN})
        self.chat = self.client.post('/chats',json={}).json()['conversation_id']
        self.url = f'/chats/{self.chat}/messages'
        self.body = {'question':'My tomato leaves are yellow.','language':'en','request_id':'id1'}
        self.prepared = {'status':'matched','language':'en','intent':'crop_symptom','question':self.body['question'],
                         'resolved_question':self.body['question'],'history':[],'knowledge_context':'[]','sources':[]}
        self.answer = {'status':'success','advice':'Check field conditions.','follow_up_question':'When did it begin?',
                       'language':'en','intent':'crop_symptom','sources':[{'entry_id':'a','source_name':'Example source',
                       'source_url':'https://example.org/source','source_attribution':'test','review_status':'expert_review_pending'}]}
        for key, args in [('chat_service.prepare_chat_question',{'return_value':self.prepared}),
                          ('chat_service.load_weather',{'return_value':('not_requested',None,None)}),
                          ('chat_service.generate_answer',{'return_value':self.answer})]:
            p=patch(key,**args); obj=p.start(); self.addCleanup(p.stop)
            if key.endswith('generate_answer'): self.generator=obj
            if key.endswith('prepare_chat_question'): self.classifier=obj
    def turn(self):
        r=self.client.post(self.url,json=self.body)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()['message_id']
    def test_auth_required(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get('/chats').status_code,401)
        self.assertEqual(self.client.post(self.url,json=self.body).status_code,401)
        self.generator.assert_not_called()
    def test_origin_required(self):
        self.assertEqual(self.client.post(self.url,json=self.body,headers={'Origin':'https://wrong.example'}).status_code,403)
        self.generator.assert_not_called()
    def test_crud_and_pagination(self):
        self.assertEqual(len(self.client.get('/chats').json()['conversations']),1)
        self.assertEqual(self.client.patch('/chats/'+self.chat,json={'title':'Tomato'}).json()['title'],'Tomato')
        self.turn()
        r=self.client.get(self.url,params={'limit':1}).json()
        self.assertEqual(len(r['messages']),1)
        second=self.client.get(self.url,params={'after':r['next_after']}).json()['messages'][0]
        self.assertTrue(second['report_eligible']); self.assertFalse(second['report_ready'])
        self.assertEqual(self.client.delete('/chats/'+self.chat).status_code,200)
        self.assertEqual(self.client.get(self.url).status_code,404)
    def test_owner_isolation(self):
        self.client.cookies.set('cropadvisor_session','b')
        self.assertEqual(self.client.get(self.url).status_code,404)
        self.assertEqual(self.client.post(self.url,json=self.body).status_code,404)
        self.assertEqual(self.client.delete('/chats/'+self.chat).status_code,404)
        self.generator.assert_not_called()
    def test_validation(self):
        for body in [{**self.body,'language':'fr'},{**self.body,'request_id':'bad id'},
                     {**self.body,'question':' '},{**self.body,'role':'assistant'},
                     {**self.body,'location':{'latitude':100,'longitude':76,'confirmed':True}}]:
            self.assertEqual(self.client.post(self.url,json=body).status_code,422)
        self.generator.assert_not_called()
    def test_replay_and_conflict(self):
        mid=self.turn()
        r=self.client.post(self.url,json=self.body).json()
        self.assertEqual(r['status'],'already_completed'); self.assertEqual(r['message_id'],mid)
        self.assertNotIn('speech_text',r)
        self.assertEqual(self.client.post(self.url,json={**self.body,'language':'ta'}).status_code,409)
        self.generator.assert_called_once()
    def test_selected_language_and_unavailable(self):
        self.generator.return_value={'status':'generation_failed','error':'HTTP 503'}
        r=self.client.post(self.url,json={**self.body,'language':'ta'}).json()
        self.assertEqual(self.generator.call_args.args[0]['language'],'ta')
        self.assertEqual(r['language'],'ta'); self.assertTrue(any('\u0b80'<=c<='\u0bff' for c in r['speech_text']))
        self.assertFalse(r['report_eligible'])
    def test_report_generation_and_reuse(self):
        mid=self.turn(); url=f'/reports/{mid}'
        with patch('report_service.generate_english_report',return_value={'status':'success','report':REPORT}) as gen:
            r=self.client.post(url); self.assertEqual(r.status_code,200,r.text)
            self.assertFalse(r.json()['reused']); self.assertTrue(self.client.post(url).json()['reused'])
            gen.assert_called_once()
            self.assertEqual(gen.call_args.args[1],self.answer['advice'])
        pdf=self.client.get(url+'/pdf')
        self.assertEqual(pdf.status_code,200,pdf.text[:100]); self.assertTrue(pdf.content.startswith(b'%PDF-'))
        self.assertIn('no-store',pdf.headers['cache-control'])
        self.client.cookies.set('cropadvisor_session','b')
        self.assertEqual(self.client.get(url+'/pdf').status_code,404)
        self.assertEqual(self.client.post(url).status_code,404)
    def test_report_rejected_answer(self):
        mid=self.turn(); url=f'/reports/{mid}'
        with patch('report_service.generate_english_report',return_value={'status':'success','report':{**REPORT,'recommended_solutions':['Apply 10 grams of pesticide.']}}):
            self.assertEqual(self.client.post(url).status_code,503)
        self.assertEqual(self.client.get(url+'/pdf').status_code,404)
    def test_report_missing_or_ineligible(self):
        mid=self.turn()
        with patch('report_service.generate_english_report') as gen:
            self.assertEqual(self.client.post('/reports/999999').status_code,404)
            self.assertEqual(self.client.post(f'/reports/{mid-1}').status_code,404)
            gen.assert_not_called()
    def test_weather_and_geocoding(self):
        with patch('advisory_api.search_locations',return_value={'status':'confirmation_required','candidates':[]}) as search:
            self.assertEqual(self.client.get('/locations/search',params={'q':'Mysuru'}).status_code,200)
            search.assert_called_once_with('Mysuru','en')
        with patch('weather_advisory.GATEWAY.get',return_value={'status':'location_confirmation_required'}) as get:
            self.assertEqual(self.client.post('/weather',json={'latitude':12,'longitude':76,'confirmed':False}).json()['status'],'location_confirmation_required')
            self.assertEqual(get.call_args.args[0],'a')
    def test_saved_weather_preserved(self):
        mid=self.turn()
        snapshot={'location':'Confirmed farm location','timezone':'Asia/Kolkata','retrieved_at':'2026-12-18T00:00:00+05:30','forecast_date':'2026-12-19','forecast_rainfall_mm':0}
        import json
        with get_connection(self.db) as c:
            c.execute('UPDATE advisory_context SET weather_json=? WHERE assistant_message_id=?',(json.dumps(snapshot),mid))
        with patch('report_service.generate_english_report',return_value={'status':'success','report':REPORT}):
            self.assertEqual(self.client.post(f'/reports/{mid}').status_code,200)
        from report_repository import get_report
        w=get_report('a',mid,db_path=self.db)['weather']
        self.assertEqual(w['forecast_date'],'2026-12-19'); self.assertEqual(w['forecast_rainfall_mm'],0)

if __name__=='__main__':
    unittest.main(verbosity=2)
