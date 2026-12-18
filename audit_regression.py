import unittest,json,inspect
from unittest.mock import patch
from pathlib import Path
from feeds import demo
import engine,importlib.util
from engine import Bar
out=Path('data/engine-audit')
source=Path('engine.py').read_text()
assert source.count("mark('Open',x.t+sec)")==1
(out/'candidate.py').write_text(source.replace("mark('Open',x.t+sec)","mark('Open',r['fill'])"))
spec=importlib.util.spec_from_file_location('candidate',out/'candidate.py')
candidate=importlib.util.module_from_spec(spec)
spec.loader.exec_module(candidate)
cfg=json.loads(Path('settings.json').read_text())['strategies'][0]
class Audit(unittest.TestCase):
    def setUp(self):
        self.data,self.now=demo()
        self.start=1767225600
    def target(self,mod=engine):
        return next(r for r in mod.scan(self.data,'4h',cfg,self.now) if r['start']==self.start)
    def test_live_clock(self):
        filled=self.target()['fill']
        self.now=filled-150
        self.data['5m']=[b for b in self.data['5m'] if b.t<self.now]
        self.data['4h']=[b for b in self.data['4h'] if b.t+14400<=self.now]
        self.data['15m']=[b for b in self.data['15m'] if b.t+900<=self.now]
        self.assertEqual(self.target()['updated']-self.now,150)
        self.assertEqual(self.target(candidate)['updated'],self.now)
    def test_closed_unchanged(self):
        self.assertEqual(self.target(),self.target(candidate))
    def test_equal_low(self):
        i=next(i for i,b in enumerate(self.data['4h']) if b.t==self.start)
        self.data['4h'][i]=self.data['4h'][i]._replace(l=self.data['4h'][i-1].l)
        self.assertFalse(any(r['start']==self.start for r in engine.scan(self.data,'4h',cfg,self.now)))
    def test_edge_close(self):
        i=next(i for i,b in enumerate(self.data['4h']) if b.t==self.start)
        for v in [self.data['4h'][i-1].l,self.data['4h'][i-1].h]:
            self.data['4h'][i]=self.data['4h'][i]._replace(c=v)
            self.assertEqual(self.target()['status'],'Failed CRT')
    def test_double(self):
        i=next(i for i,b in enumerate(self.data['4h']) if b.t==self.start)
        self.data['4h'][i]=self.data['4h'][i]._replace(h=self.data['4h'][i-1].h+1)
        self.assertEqual(self.target()['status'],'Two-sided')
    def test_wick_vs_close(self):
        for sec in [300,900,3600,14400]:
            bars=[Bar(i*sec,100,110 if i==5 else 111 if i==13 else 103,90 if i==6 else 97,100) for i in range(14)]
            self.assertEqual(len(engine.structure(bars,sec)[0]),int(sec>=3600))
            bars[-1]=bars[-1]._replace(c=110.5)
            self.assertEqual(len(engine.structure(bars,sec)[0]),1)
    def test_mss_boundary(self):
        bars=[Bar(i*300,100,110 if i==5 else 103,90 if i==6 else 97,100) for i in range(13)]
        for c,kind in [(111,'CHoCH'),(111.1,'MSS')]:
            self.assertEqual(engine.structure(bars+[Bar(3900,105,113,103,c)],300)[0][-1]['kind'],kind)
    def test_no_unconfirmed_pivot(self):
        bars=[Bar(i*300,100,110 if i==5 else 103,90 if i==9 else 97,100) for i in range(13)]
        self.assertFalse(engine.structure(bars+[Bar(3900,100,115,98,111)],300)[0])
if __name__=='__main__':unittest.main()
