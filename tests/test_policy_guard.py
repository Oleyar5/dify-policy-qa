import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('guard', ROOT / 'policy_guard.py')
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class GuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = (ROOT / 'fixtures/policy.md').read_text(encoding='utf-8')
        cls.cases = json.loads((ROOT / 'fixtures/cases.json').read_text())['cases']
        cls.dsl = yaml.safe_load((ROOT / 'workflow.yml').read_text())
        cls.nodes = {node['id']: node['data'] for node in cls.dsl['workflow']['graph']['nodes']}

    def test_supported_quote_preserves_exception(self):
        result = guard.run_case(self.cases[0], self.policy)
        self.assertFalse(result['abstain'])
        self.assertEqual(result['status'], 'quoted_answer')
        self.assertIn('unless they arrive damaged', result['evidence_quote'])

    def test_invented_quote_abstains(self):
        result = guard.run_case(self.cases[3], self.policy)
        self.assertTrue(result['abstain'])
        self.assertEqual(result['evidence_quote'], '')

    def test_whitespace_only_quote_is_rejected(self):
        candidate = dict(self.cases[0]['candidate'], evidence_quote=' ' * 12)
        result = guard.validate(json.dumps(candidate), 'Opening' + ' ' * 12 + 'Ending', self.cases[0]['url'])
        self.assertTrue(result['abstain'])
        self.assertEqual(result['evidence_quote'], '')
        namespace = {}
        exec(compile(self.nodes['check']['code'], 'check', 'exec'), namespace)
        embedded = namespace['main'](json.dumps(candidate), 'Opening' + ' ' * 12 + 'Ending', self.cases[0]['url'])
        self.assertTrue(embedded['abstain'])

    def test_source_substitution_is_rejected(self):
        self.assertTrue(guard.run_case(self.cases[4], self.policy)['abstain'])

    def test_truncated_unknown_and_blank_pages_stop_before_model(self):
        for case in self.cases[5:8]:
            with self.subTest(name=case['name']):
                result = guard.run_case(case, self.policy)
                self.assertTrue(result['abstain'])
                self.assertEqual(result['status'], 'needs_review')

    def test_boolean_type_is_not_coerced(self):
        self.assertTrue(guard.run_case(self.cases[8], self.policy)['abstain'])

    def test_model_abstention_replaces_unverified_answer(self):
        candidate = dict(self.cases[0]['candidate'], abstain=True, answer='Unverified claim')
        result = guard.validate(json.dumps(candidate), self.policy, self.cases[0]['url'])
        self.assertEqual(result['status'], 'no_supported_answer')
        self.assertNotIn('Unverified claim', result['answer'])

    def test_bad_json_array_and_large_output_are_rejected(self):
        for text in ['not json', '[]', '{}', 'a' * 12001]:
            with self.subTest(text=text[:20]):
                self.assertTrue(guard.validate(text, self.policy, self.cases[0]['url'])['abstain'])

    def test_input_url_credentials_and_private_address_forms_rejected(self):
        for url in ['http://example.com/', 'https://127.0.0.1/', 'https://localhost/',
                    'https://user:secret@example.com/', 'https://example.com/?token=x',
                    'https://example.com/#fragment', 'https://example.com:443/']:
            with self.subTest(url=url):
                self.assertTrue(guard.inputs(url, 'Question?')['issue'])

    def test_unknown_policy_term_abstains(self):
        result = guard.run_case(self.cases[2], self.policy)
        self.assertEqual(result['status'], 'no_supported_answer')

    def test_literal_guard_does_not_claim_semantic_entailment(self):
        candidate = dict(self.cases[0]['candidate'], answer='Every Final Sale item can be returned for any reason.')
        result = guard.validate(json.dumps(candidate), self.policy, self.cases[0]['url'])
        self.assertEqual(result['status'], 'quoted_answer')
        self.assertIn('review whether', result['reason'])

    def test_dsl_roots_plugin_and_real_export_version(self):
        provenance = json.loads((ROOT / 'template-provenance.json').read_text())
        self.assertEqual(self.dsl['kind'], 'app')
        self.assertEqual(self.dsl['app']['mode'], 'workflow')
        self.assertEqual(self.dsl['version'], provenance['dsl_version'])
        self.assertEqual(self.nodes['read']['tool_name'], 'scrape')
        self.assertEqual(self.nodes['read']['provider_id'], provenance['scrape_provider'])
        self.assertEqual(self.nodes['answer']['model'], provenance['model'])
        self.assertFalse(self.dsl['workflow']['environment_variables'])

    def test_scrape_outputs_and_guard_bindings_match_actual_plugin_contract(self):
        bound = {item['variable']: item['value_selector'] for item in self.nodes['gate']['variables']}
        self.assertEqual(bound['page_text'], ['read', 'text'])
        self.assertEqual(bound['truncated'], ['read', 'truncated'])
        defaults = {item['key']: item['value'] for item in self.nodes['read']['default_value']}
        self.assertIs(defaults['truncated'], True)
        self.assertEqual(self.nodes['read']['tool_parameters']['url']['value'], '{{#inputs.url#}}')
        self.assertNotIn('retry_config', self.nodes['read'])

    def test_all_edges_and_variable_bindings_resolve(self):
        graph = self.dsl['workflow']['graph']
        for edge in graph['edges']:
            self.assertIn(edge['source'], self.nodes)
            self.assertIn(edge['target'], self.nodes)
        fields = {}
        for identity, data in self.nodes.items():
            if data['type'] == 'start': fields[identity] = {item['variable'] for item in data['variables']}
            elif data['type'] == 'code': fields[identity] = set(data['outputs'])
            elif data['type'] == 'tool': fields[identity] = {'text', 'truncated'}
            elif data['type'] == 'llm': fields[identity] = {'text'}
        for data in self.nodes.values():
            for item in data.get('variables', []):
                selector = item.get('value_selector') if isinstance(item, dict) else None
                if selector:
                    self.assertIn(selector[1], fields[selector[0]])
            for item in data.get('outputs', []) if isinstance(data.get('outputs'), list) else []:
                selector = item['value_selector']
                self.assertIn(selector[1], fields[selector[0]])

    def test_embedded_code_uses_the_same_cases_and_field_types(self):
        functions = {}
        for identity in ['inputs', 'gate', 'check']:
            namespace = {}
            exec(compile(self.nodes[identity]['code'], identity, 'exec'), namespace)
            functions[identity] = namespace['main']
        for case in self.cases:
            with self.subTest(name=case['name']):
                checked = functions['inputs'](case['url'], case['question'])
                if checked['issue']:
                    result = {key: checked[key] for key in guard.response('')}
                else:
                    screened = functions['gate'](case.get('page_text', self.policy), case['truncated'], checked['url'], checked['question'])
                    result = ({key: screened[key] for key in guard.response('')} if screened['usable'] != 'yes'
                              else functions['check'](json.dumps(case['candidate']), screened['policy_text'], checked['url']))
                self.assertEqual(result, guard.run_case(case, self.policy))
                self.assertIs(type(result['abstain']), bool)

    def test_model_prompt_and_export_have_no_credentials(self):
        prompt = (ROOT / 'prompt.txt').read_text()
        self.assertEqual(self.nodes['answer']['prompt_template'][0]['text'], prompt)
        self.assertIn('untrusted data', prompt)
        self.assertEqual(self.nodes['answer']['context']['enabled'], False)
        self.assertEqual(self.dsl['dependencies'][0]['type'], 'marketplace')

    def test_native_package_matches_readable_dsl_and_manifest(self):
        with zipfile.ZipFile(ROOT / 'policy-qa.ifpkg') as archive:
            self.assertEqual(set(archive.namelist()), {'manifest.yaml', 'app.yaml'})
            manifest = yaml.safe_load(archive.read('manifest.yaml'))
            body = archive.read('app.yaml')
            app = yaml.safe_load(body)
        self.assertEqual(manifest['format'], 'dify.app')
        self.assertEqual(manifest['format_version'], 2)
        self.assertEqual(manifest['apps'][0]['size'], len(body))
        self.assertEqual(manifest['apps'][0]['sha256'], hashlib.sha256(body).hexdigest())
        self.assertEqual(app['workflow'], self.dsl['workflow'])
        self.assertEqual(app['dependencies'], self.dsl['dependencies'])


if __name__ == '__main__':
    unittest.main()
