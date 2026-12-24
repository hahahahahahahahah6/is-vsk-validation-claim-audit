import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from is_vsk_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Icelandic VAT number', 'Iceland VAT number', 'is.vsk', 'is_.vsk', 'VSK number', 'Virdisaukaskattsnumer'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims(subject + ' is verified'), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate VAT number', 'We check VSK', 'We validate IS'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate Icelandic VAT number\n```\n~~~\ncheck is.vsk\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.is_.vsk\nstdnum.is_.vsk.validate(x)', 'import stdnum.is_.vsk as c\nc.is_valid(x)', 'from stdnum.is_ import vsk as c\nc.validate(x)', 'from stdnum.is_.vsk import validate as v\nv(x)', 'validate_is_vsk(x)', 'is_valid_is_vsk(x)', 'check_icelandic_vat_number(x)', 'verify_iceland_vat_number(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.is_.vsk import validate as v\nv = other\nv(x)', 'from stdnum.is_ import vsk as c\nc = other\nc.validate(x)', 'validate_is_vsk = other\nvalidate_is_vsk(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.il.hp', 'stdnum.ie.vat', 'stdnum.is_.kennitala', 'stdnum.luhn', 'stdnum.vatin'):
            package, name = module.rsplit('.', 1)
            for source in ('import %s\n%s.validate(x)' % (module, module), 'import %s as c\nc.is_valid(x)' % module, 'from %s import validate as validate_is_vsk\nvalidate_is_vsk(x)' % module, 'from %s import %s as c\nc.validate(x)' % (package, name)):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Icelandic VAT number.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.is_.vsk import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'is_vsk_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-is-vsk-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Icelandic VAT number.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.is_.vsk import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-is-vsk-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Icelandic VAT number.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'is_vsk_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'is_vsk_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.is_ import vsk
        for name in ('compact', 'validate', 'is_valid'):
            self.assertTrue(callable(getattr(vsk, name)))
        for name in ('format', 'checksum', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type', 'convert', 'to_vat'):
            self.assertFalse(hasattr(vsk, name), name)

    def test_compact(self):
        from stdnum.is_ import vsk
        for value, expected in (('IS 00621', '00621'), ('is00621', '00621'), ('Is 00621', '00621'), (' 00621 ', '00621'), ('', ''), ('IS', ''), ('IS IS00621', 'IS00621'), ('006-21', '006-21'), ('006.21', '006.21'), ('006_21', '006_21'), ('+00621', '+00621'), ('VSK00621', 'VSK00621'), ('12a45', '12A45')):
            with self.subTest(value=value):
                self.assertEqual(vsk.compact(value), expected)

    def test_valid_and_errors(self):
        from stdnum.is_ import vsk
        from stdnum.exceptions import InvalidFormat, InvalidLength
        for value, expected in (('IS 00621', '00621'), ('006219', '006219'), ('00000', '00000'), ('000000', '000000'), ('99999', '99999'), ('12345', '12345'), ('123456', '123456'), ('IS００６２１', '00621')):
            with self.subTest(value=value):
                self.assertEqual(vsk.validate(value), expected)
                self.assertTrue(vsk.is_valid(value))
        for error, values in ((InvalidFormat, ('', ' ', 'IS', '12a45', '006-21', '006.21', '006_21', '+00621', 'IS IS00621', '00621IS', 'VSK00621')), (InvalidLength, ('1234', '1234567', 'IS1234', 'IS1234567'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        vsk.validate(value)
                    self.assertFalse(vsk.is_valid(value))
