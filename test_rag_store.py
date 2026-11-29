from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import rag_store as rag


class RagTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'index.sqlite';self.db=sqlite3.connect(self.path);self.addCleanup(self.db.close)
    def encoder(self,texts,query=False):
        return [[1.,0.] if any(w in t for w in ('情绪','难受')) else [0.,1.] for t in texts]
    def test_semantic_results_are_scoped_and_current_content_is_authoritative(self):
        index=rag.HybridIndex(self.db,'owner-a',encoder=self.encoder)
        rows=[{'id':'1','text':'情绪低落会陪我散步','revision':0},{'id':'2','text':'换电脑需要存钱','revision':0}]
        index.sync(rows)
        self.assertEqual(index.search('我难受时怎么办',rows,3)[0]['id'],'1')
        self.assertEqual(rag.HybridIndex(self.db,'owner-b',encoder=self.encoder).search('难受',rows,3),[])
        self.assertEqual(index.search('难受',[{**rows[0],'text':'已经纠正的另一件事','revision':1}],3),[])
        self.assertEqual(index.search('难受',[],3),[])
    def test_deletion_restore_and_model_changes_do_not_resurrect_old_vectors(self):
        rows=[{'id':'1','text':'情绪低落','revision':0}]
        index=rag.HybridIndex(self.db,'scope',encoder=self.encoder);index.sync(rows)
        self.assertTrue(index.search('难受',rows,3));index.sync([])
        self.assertFalse(index.search('难受',rows,3))
        index.sync([{**rows[0],'revision':2}]);self.assertTrue(index.search('难受',[{**rows[0],'revision':2}],3))
        other=rag.HybridIndex(self.db,'scope',encoder=self.encoder,model='changed')
        self.assertFalse(other.search('难受',[{**rows[0],'revision':2}],3))
    def test_chunking_preserves_source_and_filters_low_similarity(self):
        rows=[{'id':'1','text':'情绪低落。'*300,'revision':0}]
        index=rag.HybridIndex(self.db,'scope',encoder=self.encoder);index.sync(rows)
        self.assertEqual(len(index.search('难受',rows,3)),1)
        self.assertEqual(index.search('换电脑',rows,3),[])


if __name__=='__main__':unittest.main()
