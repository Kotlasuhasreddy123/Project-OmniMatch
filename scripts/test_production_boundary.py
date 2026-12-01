"""Check the deployment template's public network boundary without starting it."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('docker'), 'Docker Compose is not installed')
class ProductionBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(['docker', 'compose', '-f', str(ROOT / 'docker-compose.prod.yml'),
                                 'config', '--no-env-resolution', '--no-interpolate', '--format', 'json'],
                                check=True, capture_output=True, text=True, cwd=ROOT)
        cls.services = json.loads(result.stdout)['services']

    def test_only_proxy_ports_are_public(self):
        for service in ('backend', 'frontend', 'qdrant'):
            for port in self.services[service].get('ports', []):
                self.assertEqual(port.get('host_ip'), '127.0.0.1', service)
        self.assertEqual({port['published'] for port in self.services['nginx']['ports']}, {'80', '443'})

    def test_backend_does_not_trust_unvalidated_forwarding(self):
        command = self.services['backend']['command']
        self.assertIn('--no-proxy-headers', command)
        self.assertIn('--no-access-log', command)
        self.assertNotIn('--forwarded-allow-ips', command)

    def test_frontend_uses_same_origin_api_and_public_ids(self):
        args = self.services['frontend']['build']['args']
        self.assertEqual(args['NEXT_PUBLIC_API_URL'], '')
        self.assertIn('WORKOS_CLIENT_ID', args['NEXT_PUBLIC_WORKOS_CLIENT_ID'])
        self.assertIn('WORKOS_ORGANIZATION_ID', args['NEXT_PUBLIC_WORKOS_ORG_ID'])
        self.assertNotIn('WORKOS_API_KEY', str(args))

    def test_proxy_disables_routine_access_log(self):
        config = (ROOT / 'infrastructure/nginx/nginx.conf').read_text(encoding='utf-8')
        self.assertIn('access_log off;', config)


if __name__ == '__main__':
    unittest.main()
