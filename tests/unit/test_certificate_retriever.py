# coding: utf-8
# Copyright (c) 2016, 2026, Oracle and/or its affiliates.  All rights reserved.
# This software is dual-licensed to you under the Universal Permissive License (UPL) 1.0 as shown at https://oss.oracle.com/licenses/upl or Apache License 2.0 as shown at http://www.apache.org/licenses/LICENSE-2.0. You may choose either license.

import threading
import unittest

from oci.auth.certificate_retriever import UrlBasedCertificateRetriever


class TestUrlBasedCertificateRetrieverLocking(unittest.TestCase):
    def test_getters_release_refresh_lock_on_key_error(self):
        for method_name, cert_map in (
            ('get_private_key', {'certificate': b'dummy-cert'}),
            ('get_private_key_pem', {'certificate': b'dummy-cert'}),
            ('get_certificate_raw', {}),
        ):
            retriever = UrlBasedCertificateRetriever.__new__(UrlBasedCertificateRetriever)
            retriever._refresh_lock = threading.Lock()
            retriever.certificate_and_private_key = cert_map

            with self.assertRaises(KeyError):
                getattr(retriever, method_name)()

            acquired = retriever._refresh_lock.acquire(blocking=False)
            if acquired:
                retriever._refresh_lock.release()
            self.assertTrue(
                acquired,
                '{} leaked _refresh_lock after raising KeyError'.format(method_name),
            )
