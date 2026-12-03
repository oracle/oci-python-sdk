# coding: utf-8
# Copyright (c) 2016, 2026, Oracle and/or its affiliates.  All rights reserved.
# This software is dual-licensed to you under the Universal Permissive License (UPL) 1.0 as shown at https://oss.oracle.com/licenses/upl or Apache License 2.0 as shown at http://www.apache.org/licenses/LICENSE-2.0. You may choose either license.

import datetime
import hashlib
import json
import time
from unittest import mock

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID

import oci
from oci.auth.federation_client import X509FederationClient
from oci.auth.session_key_supplier import SessionKeySupplier

TENANCY_ID = 'ocid1.tenancy.oc1..aaaaaaaa'


def test_x509_federation_request_uses_sha256_fingerprint():
    """Requests a token from Auth Service and verifies the request is signed with a keyId built from the SHA-256 fingerprint of the leaf certificate."""

    leaf_certificate_retriever = MockLeafCertificateRetriever()
    federation_client = X509FederationClient(
        federation_endpoint='https://auth.us-ashburn-1.oraclecloud.com/v1/x509',
        tenancy_id=TENANCY_ID,
        session_key_supplier=SessionKeySupplier(),
        leaf_certificate_retriever=leaf_certificate_retriever,
        retry_strategy=oci.retry.NoneRetryStrategy(),
        circuit_breaker_strategy=oci.circuit_breaker.NoCircuitBreakerStrategy()
    )

    now = int(time.time())
    token = jwt.encode({'iat': now, 'exp': now + 3600}, 'x' * 32, algorithm='HS256')
    mock_response = mock.Mock(status_code=200, ok=True, url=federation_client.federation_endpoint, headers={}, reason='OK')
    mock_response.json.return_value = {'token': token}

    with mock.patch.object(federation_client.requests_session, 'send', return_value=mock_response) as mock_send:
        assert federation_client.get_security_token() == token

    der_certificate = leaf_certificate_retriever.certificate.public_bytes(Encoding.DER)
    expected_fingerprint = ':'.join('{:02x}'.format(b) for b in hashlib.sha256(der_certificate).digest())
    expected_key_id = '{}/fed-x509-sha256/{}'.format(TENANCY_ID, expected_fingerprint)

    request = mock_send.call_args[0][0]
    assert request.headers['authorization'].startswith(
        'Signature algorithm="rsa-sha256",headers="date (request-target) content-length content-type x-content-sha256",keyId="{}",signature='.format(expected_key_id)
    )
    assert json.loads(request.body)['fingerprintAlgorithm'] == 'SHA256'


class MockLeafCertificateRetriever:

    def __init__(self):
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, 'instance'),
            x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, 'opc-tenant:{}'.format(TENANCY_ID))
        ])
        now = datetime.datetime.now(datetime.timezone.utc)
        self.certificate = x509.CertificateBuilder() \
            .subject_name(name) \
            .issuer_name(name) \
            .public_key(self.private_key.public_key()) \
            .serial_number(1) \
            .not_valid_before(now) \
            .not_valid_after(now + datetime.timedelta(days=1)) \
            .sign(self.private_key, hashes.SHA256())

    def refresh(self):
        pass

    def get_certificate_raw(self):
        return self.certificate.public_bytes(Encoding.PEM)

    def get_certificate_as_certificate(self):
        return self.certificate

    def get_private_key(self):
        return self.private_key
