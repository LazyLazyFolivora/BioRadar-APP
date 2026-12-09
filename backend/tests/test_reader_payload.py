import json
import unittest

from radar_backend.documents import summary_v11


class ReaderPayloadTests(unittest.TestCase):
    def test_reader_document_does_not_transfer_internal_retrieval_payload(self):
        coverage = {'gaps': ['internal-tool-error'], 'trace': [{'raw': 'x' * 400000}]}
        source = {'id': 'article', 'kind': 'brief', 'coverage': coverage,
                  'summary': 'Readable summary', 'body': 'Readable body'}
        document = summary_v11(source)
        self.assertEqual(document['body'], 'Readable body')
        self.assertEqual(document['coverage'], {'gaps': ['部分问题尚缺少资料支持。']})
        self.assertNotIn('internal-tool-error', json.dumps(document))
        self.assertLess(len(json.dumps(document)), 2000)
        self.assertIs(source['coverage'], coverage)
        self.assertEqual(len(coverage['trace'][0]['raw']), 400000)

    def test_no_gap_does_not_invent_a_limitation_and_list_items_stay_compact(self):
        self.assertEqual(summary_v11({'id': 'report', 'kind': 'topic_report',
                                     'coverage': {'trace': []}})['coverage'], {'gaps': []})
        self.assertNotIn('coverage', summary_v11({'id': 'summary', 'kind': 'brief'}))
