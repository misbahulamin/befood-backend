ANALYTICS_TAG = 'Analytics'
ANALYTICS_ADMIN_TAG = 'Web Analytics'

EVENT_INGEST_EXAMPLE = {
    'event_id': '550e8400-e29b-41d4-a716-446655440000',
    'event_name': 'package_card_impression',
    'platform': 'android',
    'occurred_at': '2026-12-11T12:00:00Z',
    'anonymous_id': 'anon-abc-123',
    'installation_id': '7c9e6679-7425-40de-944b-e07fc1f90ae7',
    'flow_id': '8f3c2a1b-4d5e-6789-abcd-ef0123456789',
    'environment': 'production',
    'properties': {
        'screen': 'home_packages',
        'package_id': '12',
        'package_public_id': 'a1b2c3d4-e5f6-7890-abcd-ef1234567890',
    },
    'app_version': '1.4.0',
    'os_name': 'android',
}

BATCH_INGEST_EXAMPLE = {
    'events': [EVENT_INGEST_EXAMPLE],
}
