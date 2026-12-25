import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import knowledge_retriever as kr
from relevant_retriever import retrieve_relevant
from symptom_ranker import rank_symptoms
from database import initialize_database, get_connection
from chat_service import answer_chat_question
from chat_turn_guard import ChatTurnConflict
from conversation_context import get_conversation_context


# Synthetic records used only to exercise retrieval logic, not farming advice.
RECORDS = [
    {"id":"b", "crop_id":"brinjal", "category":"pest_control",
     "aliases":{"en":["brinjal","eggplant"],"ta":["கத்தரிக்காய்"],"kn":["ಬದನೆಕಾಯಿ"]},
     "symptom_groups":[["holes in fruits","காய்களில் துளைகள்","ಕಾಯಿಗಳಲ್ಲಿ ರಂಧ್ರಗಳು"]]},
    {"id":"t", "crop_id":"tomato", "category":"crop_symptom",
     "aliases":{"en":["tomato"],"ta":["தக்காளி"],"kn":["ಟೊಮೇಟೊ"]}}
]


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        (self.folder/'sample.json').write_text(json.dumps(RECORDS, ensure_ascii=False), encoding='utf-8')
        self.patch = patch.object(kr, '_records', kr.load_knowledge(self.folder))
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_multilingual_concurrent_retrieval(self):
        queries = ["My brinjal has holes in fruits", "கத்தரிக்காய் காய்களில் துளைகள்", "ಬದನೆಕಾಯಿ ಕಾಯಿಗಳಲ್ಲಿ ರಂಧ್ರಗಳು"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda q: retrieve_relevant(q, 'pest_control'), queries*30))
        for result in results:
            self.assertEqual(result['status'], 'matched')
            self.assertEqual([r['id'] for r in result['records']], ['b'])

    def test_results_are_independent(self):
        row = kr.retrieve('brinjal', intent='pest_control')[0]
        row['aliases']['en'].clear()
        row['id'] = 'modified'
        self.assertEqual(kr.retrieve('brinjal', intent='pest_control')[0]['id'], 'b')

    def test_duplicate_ids_rejected(self):
        (self.folder/'duplicate.json').write_text(json.dumps(RECORDS), encoding='utf-8')
        with self.assertRaises(ValueError):
            kr.load_knowledge(self.folder)

    def test_alias_boundaries_and_intent(self):
        self.assertFalse(kr.retrieve('brinjalish', intent='pest_control'))
        self.assertFalse(kr.retrieve('brinjal', intent='weather'))
        self.assertFalse(kr.retrieve('brinjal', intent='unrelated'))
        self.assertEqual(len(kr.retrieve(' BRINJAL ', intent='pest_control')), 1)

    def test_multiple_crops_require_clarification(self):
        self.assertEqual(retrieve_relevant('brinjal and tomato holes in fruits', 'pest_control')['status'], 'ambiguous')

    def test_negation_requires_clarification(self):
        for query in ['no holes in fruits', 'காய்களில் துளைகள் இல்லை', 'ಕಾಯಿಗಳಲ್ಲಿ ರಂಧ್ರಗಳು ಇಲ್ಲ']:
            self.assertEqual(rank_symptoms(query, RECORDS)['status'], 'clarification_required')


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name)/'test.db'
        initialize_database(self.db)
        with get_connection(self.db) as c:
            c.executemany('INSERT INTO users(user_id,google_sub) VALUES (?,?)', [('a','a'),('b','b')])
            c.executemany('INSERT INTO conversations(conversation_id,user_id) VALUES (?,?)', [('x','a'),('y','b')])
        self.answer = {'status':'success', 'advice':'Check actual field conditions.', 'follow_up_question':'When did it begin?', 'language':'en','intent':'crop_symptom','sources':[]}
        self.patches = [
            patch('chat_service.prepare_chat_question', side_effect=self.prepare),
            patch('chat_service.load_weather', return_value=('not_requested', None, None)),
            patch('chat_service.generate_answer', side_effect=lambda p: dict(self.answer))
        ]
        self.prepare_mock, self.weather_mock, self.generate_mock = [p.start() for p in self.patches]
        for p in self.patches:
            self.addCleanup(p.stop)

    def prepare(self, owner, chat, question, *, db_path=None):
        history = get_conversation_context(owner, chat, db_path=db_path)['messages']
        return {'status':'matched','language':'en','intent':'crop_symptom','question':question,
                'resolved_question':question, 'knowledge_context':'[]','sources':[], 'history':history}

    def call(self, request_id=None, question='My tomato leaves are yellow.', owner='a', chat='x', location=None):
        return answer_chat_question(owner,chat,question,db_path=self.db,request_id=request_id,location=location)

    def counts(self):
        with get_connection(self.db) as c:
            return tuple(c.execute('SELECT count(*) FROM '+name).fetchone()[0] for name in ('messages','advisory_context','chat_turn_receipts'))

    def test_successful_retry_does_not_generate_again(self):
        first = self.call('id1')
        second = self.call('id1')
        self.assertEqual(second['status'],'already_completed')
        self.assertEqual(second['message_id'],first['message_id'])
        self.assertEqual(second['messages_saved'],0)
        self.assertNotIn('weather',second)
        self.assertNotIn('speech_text',second)
        self.generate_mock.assert_called_once()
        self.assertEqual(self.counts(),(2,1,1))

    def test_same_id_different_payload(self):
        self.call('id1')
        with self.assertRaises(ChatTurnConflict):
            self.call('id1','Different question')
        self.generate_mock.assert_called_once()

    def test_owner_rejected_before_ai(self):
        with self.assertRaises(PermissionError):
            self.call('id1',owner='b')
        self.prepare_mock.assert_not_called()
        self.generate_mock.assert_not_called()

    def test_same_chat_concurrent_different_ids(self):
        barrier = Barrier(2,timeout=10)
        def generate(prepared):
            barrier.wait()
            return dict(self.answer)
        self.generate_mock.side_effect = generate
        def task(i):
            try:
                return self.call('id'+str(i))['status']
            except ChatTurnConflict:
                return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(task,range(2)))
        self.assertCountEqual(results,['success','conflict'])
        self.assertEqual(self.counts(),(2,1,1))

    def test_same_chat_concurrent_same_id(self):
        barrier = Barrier(2,timeout=10)
        def generate(prepared):
            barrier.wait()
            return dict(self.answer)
        self.generate_mock.side_effect = generate
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.call('same'),range(2)))
        self.assertCountEqual([r['status'] for r in results],['success','already_completed'])
        self.assertEqual(len({r['message_id'] for r in results}),1)
        self.assertEqual(self.counts(),(2,1,1))

    def test_independent_conversations_and_history(self):
        barrier = Barrier(2,timeout=10)
        def generate(prepared):
            barrier.wait()
            return dict(self.answer)
        self.generate_mock.side_effect = generate
        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(self.call,'same','Tomato problem','a','x')
            b = pool.submit(self.call,'same','Brinjal problem','b','y')
            self.assertEqual(a.result()['status'],'success')
            self.assertEqual(b.result()['status'],'success')
        self.generate_mock.side_effect = lambda p: dict(self.answer)
        self.call('second','What should I do next?')
        history = self.generate_mock.call_args.args[0]['history']
        self.assertEqual(len(history),2)
        self.assertEqual(history[0]['content'],'Tomato problem')
        self.assertNotIn('Brinjal problem',str(history))
        self.assertEqual(self.counts(),(6,3,3))

    def test_failed_turn_not_receipted(self):
        self.generate_mock.side_effect = None
        self.generate_mock.return_value = {'status':'generation_failed','error':'unsafe_answer','advice':'REJECTED'}
        r = self.call('retry')
        self.assertNotIn('REJECTED',str(r))
        self.assertEqual(self.counts(),(0,0,0))
        self.generate_mock.return_value = self.answer
        self.assertEqual(self.call('retry')['status'],'success')

    def test_atomic_receipt_rollback(self):
        with get_connection(self.db) as c:
            c.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON chat_turn_receipts BEGIN SELECT RAISE(ABORT,'synthetic'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.call('rollback')
        self.assertEqual(self.counts(),(0,0,0))

    def test_delete_cascades(self):
        self.call('id1')
        with get_connection(self.db) as c:
            c.execute("DELETE FROM conversations WHERE conversation_id='x'")
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
        self.assertEqual(self.counts(),(0,0,0))
        with self.assertRaises(PermissionError):
            self.call('id1')

    def test_legacy_call_and_validation(self):
        self.assertEqual(self.call()['status'],'success')
        self.assertEqual(self.counts(),(2,1,0))
        for request_id in ('bad id','', 'a'*129):
            with self.assertRaises(ValueError):
                self.call(request_id)
        with self.assertRaises(ValueError):
            self.call('id2',' ')


if __name__ == '__main__':
    unittest.main(verbosity=2)
