# coding: utf-8
# Copyright (c) 2016, 2026, Oracle and/or its affiliates.  All rights reserved.
# This software is dual-licensed to you under the Universal Permissive License (UPL) 1.0 as shown at https://oss.oracle.com/licenses/upl or Apache License 2.0 as shown at http://www.apache.org/licenses/LICENSE-2.0. You may choose either license.

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import oci
from oci.exceptions import MaximumWaitTimeExceeded, ServiceError
from oci.request import Request
from oci.response import Response
from oci.util import WAIT_RESOURCE_NOT_FOUND


class Clock:
    def __init__(self):
        self.elapsed = 0
        self.sleeps = []

    def time(self):
        return self.elapsed

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.elapsed += seconds

    def advance(self, seconds):
        self.elapsed += seconds


class MockSigner:
    def __init__(self):
        self.refresh_count = 0

    def refresh_security_token(self):
        self.refresh_count += 1


class MockBaseClient:
    def __init__(self, fetch_func=None, principal_signer=False):
        self.fetch_func = fetch_func
        self.principal_signer = principal_signer
        self.signer = MockSigner()
        self.requests = []

    def request(self, request):
        self.requests.append(request)
        return self.fetch_func()

    def is_instance_principal_or_resource_principal_signer(self):
        return self.principal_signer


class MockClient:
    def __init__(self, fetch_func=None, principal_signer=False):
        self.base_client = MockBaseClient(fetch_func, principal_signer)


class TestWaiterDeadlines(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.time_patch = patch('oci.waiter.time.time', self.clock.time)
        self.sleep_patch = patch('oci.waiter.time.sleep', self.clock.sleep)
        self.network_patch = patch(
            'oci._vendor.requests.sessions.Session.request',
            side_effect=AssertionError('Waiter unit tests must not make HTTP requests'))
        self.time_patch.start()
        self.sleep_patch.start()
        self.network_patch.start()
        self.addCleanup(self.time_patch.stop)
        self.addCleanup(self.sleep_patch.stop)
        self.addCleanup(self.network_patch.stop)

    def response(self, state='PENDING'):
        return Response(
            200, {}, SimpleNamespace(lifecycle_state=state),
            Request('GET', 'https://example.invalid/resource'))

    def assert_pending_timeout(self, budget):
        initial = self.response()
        fetched = []

        def fetch(response=None):
            fetched.append(response)
            return self.response()

        with self.assertRaises(MaximumWaitTimeExceeded):
            oci.wait_until(
                MockClient(), initial, 'lifecycle_state', 'READY',
                max_wait_seconds=budget, fetch_func=fetch)

        self.assertGreater(len(fetched), 0)
        self.assertLessEqual(self.clock.elapsed, budget)
        self.assertAlmostEqual(self.clock.elapsed, budget)
        self.assertEqual(initial.data.lifecycle_state, 'PENDING')

    def test_pending_two_second_budget(self):
        self.assert_pending_timeout(2)

    def test_pending_five_second_budget(self):
        self.assert_pending_timeout(5)

    def test_pending_ten_second_budget(self):
        self.assert_pending_timeout(10)

    def test_pending_fractional_budget_clips_first_sleep(self):
        self.assert_pending_timeout(0.5)

    def test_terminal_response_on_final_allowed_poll(self):
        initial = self.response()
        terminal = self.response('READY')
        responses = iter([self.response(), self.response(), terminal])

        result = oci.wait_until(
            MockClient(), initial, 'lifecycle_state', 'READY',
            max_wait_seconds=5, fetch_func=lambda response=None: next(responses))

        self.assertIs(result, terminal)
        self.assertLessEqual(self.clock.elapsed, 5)
        self.assertEqual(initial.data.lifecycle_state, 'PENDING')

    def test_evaluate_response_on_final_allowed_poll(self):
        terminal = self.response('READY')
        responses = iter([self.response(), self.response(), terminal])

        result = oci.wait_until(
            MockClient(), self.response(), max_wait_seconds=5,
            evaluate_response=lambda response: response.data.lifecycle_state == 'READY',
            fetch_func=lambda response=None: next(responses))

        self.assertIs(result, terminal)
        self.assertLessEqual(self.clock.elapsed, 5)

    def test_time_spent_fetching_reduces_remaining_sleep(self):
        calls = []

        def fetch(response=None):
            calls.append(response)
            if len(calls) == 1:
                self.clock.advance(3)
            return self.response()

        with self.assertRaises(MaximumWaitTimeExceeded):
            oci.wait_until(
                MockClient(), self.response(), 'lifecycle_state', 'READY',
                max_wait_seconds=5, fetch_func=fetch)

        self.assertLessEqual(self.clock.elapsed, 5)
        self.assertLessEqual(sum(self.clock.sleeps), 2)
        self.assertEqual(len(calls), 2)

    def test_time_spent_in_callback_reduces_remaining_sleep(self):
        callbacks = []

        def callback(times_checked, response):
            callbacks.append((times_checked, response))
            if times_checked == 1:
                self.clock.advance(3)

        with self.assertRaises(MaximumWaitTimeExceeded):
            oci.wait_until(
                MockClient(), self.response(), 'lifecycle_state', 'READY',
                max_wait_seconds=5, wait_callback=callback,
                fetch_func=lambda response=None: self.response())

        self.assertLessEqual(self.clock.elapsed, 5)
        self.assertLessEqual(sum(self.clock.sleeps), 2)
        self.assertEqual([count for count, response in callbacks], [1, 2])
        self.assertTrue(all(response.data.lifecycle_state == 'PENDING'
                            for count, response in callbacks))

    def test_callback_receives_pending_responses_before_final_poll(self):
        first = self.response()
        second = self.response()
        terminal = self.response('READY')
        responses = iter([first, second, terminal])
        callbacks = []

        result = oci.wait_until(
            MockClient(), self.response(), 'lifecycle_state', 'READY',
            max_wait_seconds=5,
            fetch_func=lambda response=None: next(responses),
            wait_callback=lambda count, response: callbacks.append((count, response)))

        self.assertIs(result, terminal)
        self.assertEqual(callbacks, [(1, first), (2, second)])
        self.assertLessEqual(self.clock.elapsed, 5)

    def test_initial_terminal_response_with_zero_budget(self):
        initial = self.response('READY')
        client = MockClient()

        result = oci.wait_until(
            client, initial, 'lifecycle_state', 'READY', max_wait_seconds=0)

        self.assertIs(result, initial)
        self.assertEqual(self.clock.sleeps, [])
        self.assertEqual(client.base_client.requests, [])

    def test_initial_terminal_response_with_positive_budget(self):
        initial = self.response('READY')
        client = MockClient()

        result = oci.wait_until(
            client, initial, 'lifecycle_state', 'READY', max_wait_seconds=10)

        self.assertIs(result, initial)
        self.assertEqual(self.clock.sleeps, [])
        self.assertEqual(client.base_client.requests, [])

    def test_pending_zero_budget_does_not_sleep_or_fetch(self):
        client = MockClient()

        with self.assertRaises(MaximumWaitTimeExceeded):
            oci.wait_until(
                client, self.response(), 'lifecycle_state', 'READY',
                max_wait_seconds=0)

        self.assertEqual(self.clock.sleeps, [])
        self.assertEqual(client.base_client.requests, [])

    def test_default_polling_returns_terminal_response(self):
        initial = self.response()
        first = self.response()
        terminal = self.response('READY')
        responses = iter([first, terminal])
        client = MockClient(fetch_func=lambda: next(responses))

        result = oci.wait_until(client, initial, 'lifecycle_state', 'READY')

        self.assertIs(result, terminal)
        self.assertEqual(client.base_client.requests, [initial.request, first.request])
        self.assertEqual(self.clock.elapsed, 3)
        self.assertEqual(initial.data.lifecycle_state, 'PENDING')

    def test_maximum_interval_remains_capped(self):
        with self.assertRaises(MaximumWaitTimeExceeded):
            oci.wait_until(
                MockClient(), self.response(), 'lifecycle_state', 'READY',
                max_wait_seconds=5, max_interval_seconds=2,
                fetch_func=lambda response=None: self.response())

        self.assertEqual(self.clock.elapsed, 5)
        self.assertTrue(all(interval <= 2 for interval in self.clock.sleeps))

    def test_not_found_can_return_the_original_sentinel(self):
        error = ServiceError(404, 'NotFound', {}, 'Resource was not found')

        def fetch(response=None):
            raise error

        result = oci.wait_until(
            MockClient(), self.response(), 'lifecycle_state', 'READY',
            succeed_on_not_found=True, fetch_func=fetch)

        self.assertIs(result, WAIT_RESOURCE_NOT_FOUND)
        self.assertEqual(self.clock.elapsed, 1)

    def test_not_found_is_raised_without_opt_in(self):
        error = ServiceError(404, 'NotFound', {}, 'Resource was not found')

        def fetch(response=None):
            raise error

        with self.assertRaises(ServiceError) as raised:
            oci.wait_until(
                MockClient(), self.response(), 'lifecycle_state', 'READY',
                fetch_func=fetch)

        self.assertIs(raised.exception, error)

    def test_other_service_errors_are_raised(self):
        error = ServiceError(500, 'InternalServerError', {}, 'Request failed')

        def fetch(response=None):
            raise error

        with self.assertRaises(ServiceError) as raised:
            oci.wait_until(
                MockClient(), self.response(), 'lifecycle_state', 'READY',
                fetch_func=fetch)

        self.assertIs(raised.exception, error)

    def test_principal_signer_retries_unauthorized_twice(self):
        error = ServiceError(401, 'NotAuthenticated', {}, 'Authentication failed')
        client = MockClient(principal_signer=True)
        calls = []

        def fetch(response=None):
            calls.append(response)
            raise error

        with self.assertRaises(ServiceError) as raised:
            oci.wait_until(
                client, self.response(), 'lifecycle_state', 'READY',
                fetch_func=fetch)

        self.assertIs(raised.exception, error)
        self.assertEqual(len(calls), 3)
        self.assertEqual(client.base_client.signer.refresh_count, 2)

    def test_other_signers_do_not_retry_unauthorized(self):
        error = ServiceError(401, 'NotAuthenticated', {}, 'Authentication failed')
        client = MockClient()
        calls = []

        def fetch(response=None):
            calls.append(response)
            raise error

        with self.assertRaises(ServiceError) as raised:
            oci.wait_until(
                client, self.response(), 'lifecycle_state', 'READY',
                fetch_func=fetch)

        self.assertIs(raised.exception, error)
        self.assertEqual(len(calls), 1)
        self.assertEqual(client.base_client.signer.refresh_count, 0)
