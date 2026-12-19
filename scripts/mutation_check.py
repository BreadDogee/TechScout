"""Five small intentional defects; run selected tests in temporary copies."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root=Path(__file__).resolve().parents[1]
mutations=[
 ('budget-boundary','domain/ranking.py','c.total_rub <= p.budget_rub','c.total_rub < p.budget_rub','tests/test_selection.py::test_hard_constraints'),
 ('unknown-nfc','domain/ranking.py','c.nfc_payment is True','c.nfc_payment is not False','tests/test_selection.py::test_hard_constraints'),
 ('unavailable-offer','domain/ranking.py','c.is_active and c.in_stock and','c.is_active and','tests/test_selection.py::test_hard_constraints'),
 ('authorization','api/auth.py','if body["role"] != "admin":','if False:','tests/test_api.py::test_role_and_expired_token'),
 ('idempotency','adapters/memory.py','if old_digest != fingerprint:','if False:','tests/test_selection.py::test_empty_and_idempotency'),
]
for label,file,old,new,target in mutations:
 with tempfile.TemporaryDirectory() as t:
  temp=Path(t)
  shutil.copytree(root/'src',temp/'src',ignore=shutil.ignore_patterns('__pycache__'))
  shutil.copytree(root/'tests',temp/'tests',ignore=shutil.ignore_patterns('__pycache__'))
  shutil.copy(root/'pyproject.toml',temp)
  path=temp/'src/techscout'/file
  content=path.read_text();assert old in content;path.write_text(content.replace(old,new,1))
  env=dict(os.environ,PYTHONPATH=str(temp/'src'))
  r=subprocess.run([sys.executable,'-m','pytest','-q',target],cwd=temp,env=env,capture_output=True,text=True)
  outcome='detected' if r.returncode==1 and 'failed' in r.stdout else 'survived' if r.returncode==0 else 'inconclusive'
  print(f'{label}: {outcome} (exit={r.returncode})')
