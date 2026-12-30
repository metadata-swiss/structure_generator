import os
import unittest
from unittest.mock import patch

os.environ.setdefault('SECRET_KEY', 'test-only-secret-key-at-least-32-characters')

import app as application


class CrossSiteRequestTests(unittest.TestCase):
    def setUp(self):
        self.client = application.app.test_client()
        self.allowed = patch.object(
            application, '_ALLOWED_ORIGINS',
            {application._parse_origin('https://public.example')},
        )
        self.allowed.start()
        self.addCleanup(self.allowed.stop)

    def post(self, **headers):
        return self.client.post('/api/reset', base_url='http://internal:8080', headers=headers)

    def test_public_origin_behind_proxy(self):
        response = self.post(Origin='https://public.example', **{'Sec-Fetch-Site': 'same-origin'})
        self.assertEqual(response.status_code, 200)

    def test_public_referer_behind_proxy(self):
        response = self.post(Referer='https://public.example/editor?tab=1')
        self.assertEqual(response.status_code, 200)

    def test_direct_origin_and_missing_headers(self):
        self.assertEqual(self.post(Origin='http://internal:8080').status_code, 200)
        self.assertEqual(self.post().status_code, 200)

    def test_untrusted_or_invalid_origins_are_rejected(self):
        for origin in ('https://evil.example', 'null', 'https://public.example:444',
                       'http://public.example', 'https://public.example/path',
                       'https://public.example:bad'):
            with self.subTest(origin=origin):
                self.assertEqual(self.post(Origin=origin).status_code, 403)

    def test_forwarded_headers_do_not_grant_trust(self):
        for header in ('X-Forwarded-Host', 'X-Original-Host'):
            with self.subTest(header=header):
                response = self.post(Origin='https://evil.example', **{header: 'evil.example'})
                self.assertEqual(response.status_code, 403)

    def test_configured_origin_passes_sec_fetch_site_check(self):
        for site in ('cross-site', 'same-site'):
            with self.subTest(site=site):
                response = self.post(Origin='https://public.example', **{'Sec-Fetch-Site': site})
                self.assertEqual(response.status_code, 200)

    def test_unlisted_origin_rejected_by_sec_fetch_site_check(self):
        response = self.post(Origin='https://evil.example', **{'Sec-Fetch-Site': 'cross-site'})
        self.assertEqual(response.status_code, 403)

    def test_direct_origin_does_not_bypass_sec_fetch_site_check(self):
        response = self.post(Origin='http://internal:8080', **{'Sec-Fetch-Site': 'cross-site'})
        self.assertEqual(response.status_code, 403)

    def test_origin_takes_precedence_over_referer(self):
        response = self.post(Origin='https://evil.example', Referer='https://public.example/')
        self.assertEqual(response.status_code, 403)

    def test_safe_requests_are_not_blocked(self):
        response = self.client.get('/health', headers={'Sec-Fetch-Site': 'cross-site'})
        self.assertEqual(response.status_code, 200)


class AllowedOriginsConfigurationTests(unittest.TestCase):
    def test_normalizes_origins_and_default_ports(self):
        with patch.dict(os.environ, {'ALLOWED_ORIGINS': ' https://PUBLIC.example:443, http://other.example:8080 '}):
            self.assertEqual(application._configured_allowed_origins(), {
                ('https', 'public.example', 443), ('http', 'other.example', 8080),
            })

    def test_invalid_configuration_fails_at_startup(self):
        for value in ('public.example', 'https://public.example/path',
                      'https://user@public.example', 'https://public.example:bad'):
            with self.subTest(value=value), patch.dict(os.environ, {'ALLOWED_ORIGINS': value}):
                with self.assertRaises(RuntimeError):
                    application._configured_allowed_origins()


if __name__ == '__main__':
    unittest.main()
