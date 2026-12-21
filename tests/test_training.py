import sys, unittest, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'training'))
from data import ROW, load, splits
from model import JEPA, batch_loss
from train import passes
import torch
import numpy as np

class Tests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'model'
            net=JEPA()
            p.write_bytes(net.binary(12))
            other,version=JEPA.read(p)
            self.assertEqual(version,12)
            for a,b in zip(net.parameters(),other.parameters()): self.assertTrue(torch.equal(a,b))
            p.write_bytes(p.read_bytes()[:-2])
            with self.assertRaises(ValueError): JEPA.read(p)
    def test_v2_roundtrip(self):
        from readout import decode
        with tempfile.TemporaryDirectory() as d:
            net=JEPA()
            net.head=torch.randn(2,33)
            path=Path(d)/'scored.bin'
            path.write_bytes(net.binary(42))
            new,_=JEPA.read(path)
            z=torch.randn(10,32)
            self.assertTrue(torch.equal(decode(new,z),decode(net,z)))
            self.assertEqual(len(path.read_bytes()),62488)

    def test_species_records(self):
        with tempfile.TemporaryDirectory() as d:
            rows=np.zeros(7,dtype=ROW)
            rows['player']=np.arange(7)
            for j in (1,145):rows['values'][:,j:j+120:8]=1
            path=Path(d)/'mixed.jep'
            path.write_bytes(b'JEP2'+rows.tobytes())
            self.assertEqual(load(path)[1],1)
            path.write_bytes(b'JEP1'+rows.tobytes())
            with self.assertRaises(ValueError):load(path)
            rows['player'][6]=7
            path.write_bytes(b'JEP2'+rows.tobytes())
            with self.assertRaises(ValueError):load(path)

    def test_no_collapsed(self):
        self.assertFalse(passes({'latent_std':0.}))
    def test_split(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(3):
                rows=np.zeros(2,dtype=ROW)
                rows['seed']=i
                for j in (1,145):rows['values'][:,j:j+120:8]=1
                rows['player'][1]=1
                path=Path(d)/f'{i}.jep'
                path.write_bytes(b'JEP1'+rows.tobytes())
            sets,sources=splits(Path(d),1,2)
            self.assertEqual([len(s) for s in sets],[2,2,2])
            self.assertEqual([s['players'] for s in sources],[1]*3)
            rows['seed'][0]=1
            path.write_bytes(b'JEP1'+rows.tobytes())
            with self.assertRaises(ValueError):splits(Path(d),1,2)
            path.write_bytes(b'JEP1bad')
            with self.assertRaises(ValueError):load(path)
    def test_teacher_no_grad(self):
        net=JEPA()
        target=JEPA().encoder
        loss=batch_loss(net,target,torch.randn(32,272))
        loss.backward()
        self.assertTrue(all(p.grad is None for p in target.parameters()))
        self.assertTrue(all(p.grad is not None for p in net.parameters()))
if __name__=='__main__':unittest.main()
