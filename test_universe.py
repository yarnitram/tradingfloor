import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from universe import DIRECTORY, symbols, refresh


def row(name, state=0, kind=1, settle='USDT'):
    return dict(symbol=name, state=state, futureType=kind, settleCoin=settle)


class Discovery(unittest.TestCase):
    def test_full_contract_directory(self):
        self.assertEqual(DIRECTORY, 'https://api.mexc.com/api/v1/contract/detail')

    def test_eligible(self):
        a = row('1000ABC_USDT')
        rows = [a, a, row('OTHER_USDT',4), row('D_USDT',0,2), row('A_USDC',0,1,'USDC')]
        self.assertEqual(symbols(dict(success=True,data=rows)), {'1000ABC_USDT'})

    def test_changes_and_bad_snapshot(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'pairs.json'
            with patch('universe.get',side_effect=[dict(success=True,data=[row(v+'_USDT')])
                                                    for v in ('ABC','DEF')]+[dict(success=True,data=[])]):
                refresh(path)
                delta = refresh(path)
                self.assertEqual(delta['removed'], ['ABC_USDT'])
                self.assertEqual(delta['added'], ['DEF_USDT'])
                before = path.read_bytes()
                with self.assertRaises(ValueError):
                    refresh(path)
                self.assertEqual(path.read_bytes(), before)
