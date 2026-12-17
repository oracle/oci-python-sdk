# coding: utf-8
# Copyright (c) 2016, 2026, Oracle and/or its affiliates.  All rights reserved.
# This software is dual-licensed to you under the Universal Permissive License (UPL) 1.0 as shown at https://oss.oracle.com/licenses/upl or Apache License 2.0 as shown at http://www.apache.org/licenses/LICENSE-2.0. You may choose either license.

import contextlib
import json
import unittest
from unittest.mock import patch

import oci
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def scim_page(collection, resource, names, start_index, total, items_per_page,
              next_page=None):
    data = collection(
        resources=[resource(id=name) for name in names],
        start_index=start_index,
        total_results=total,
        items_per_page=items_per_page)
    headers = {'opc-request-id': 'request-{}'.format(start_index)}
    if next_page is not None:
        headers['opc-next-page'] = next_page
    return oci.Response(200, headers, data, object())


def scim_call(pages, calls):
    def list_resources(**kwargs):
        if 'page' in kwargs:
            raise AssertionError('SCIM list operations accept start_index, not page')
        calls.append(kwargs.copy())
        index = kwargs.get('start_index', 1)
        if index not in pages:
            raise AssertionError('Unexpected SCIM start index: {}'.format(index))
        return pages[index]
    return list_resources


class TestSCIMPagination(unittest.TestCase):
    @contextlib.contextmanager
    def require_scim_support(self):
        try:
            yield
        except AttributeError as error:
            self.fail('The public paginator must support SCIM resource lists: {}'.format(error))

    def check_all_results(self, collection, resource):
        first = scim_page(collection, resource, ['first', 'second'], 1, 3, 2)
        last = scim_page(collection, resource, ['third'], 3, 3, 1)
        calls = []
        with self.require_scim_support():
            response = oci.pagination.list_call_get_all_results(
                scim_call({1: first, 3: last}, calls), attributes='id')
        self.assertEqual([item.id for item in response.data], ['first', 'second', 'third'])
        self.assertEqual(response.status, last.status)
        self.assertIs(response.headers, last.headers)
        self.assertIs(response.request, last.request)
        self.assertEqual(calls, [{'attributes': 'id'}, {'attributes': 'id', 'start_index': 3}])

    def test_groups_all_results_aggregate_resources(self):
        self.check_all_results(oci.identity_domains.models.Groups, oci.identity_domains.models.Group)

    def test_users_all_results_aggregate_resources(self):
        self.check_all_results(oci.identity_domains.models.Users, oci.identity_domains.models.User)

    def check_record_generator(self, collection, resource):
        first = scim_page(collection, resource, ['first', 'second'], 1, 3, 2)
        last = scim_page(collection, resource, ['third'], 3, 3, 1)
        calls = []
        with self.require_scim_support():
            records = list(oci.pagination.list_call_get_all_results_generator(
                scim_call({1: first, 3: last}, calls), 'record'))
        self.assertEqual(records, first.data.resources + last.data.resources)
        self.assertIs(records[0], first.data.resources[0])
        self.assertEqual(len(calls), 2)

    def test_groups_record_generator_yields_resource_models(self):
        self.check_record_generator(oci.identity_domains.models.Groups, oci.identity_domains.models.Group)

    def test_users_record_generator_yields_resource_models(self):
        self.check_record_generator(oci.identity_domains.models.Users, oci.identity_domains.models.User)

    def test_response_generator_uses_body_pagination_not_header(self):
        first = scim_page(oci.identity_domains.models.Groups,
                          oci.identity_domains.models.Group, ['first'], 1, 2, 1)
        last = scim_page(oci.identity_domains.models.Groups,
                         oci.identity_domains.models.Group, ['second'], 2, 2, 1,
                         next_page='not-a-SCIM-page-parameter')
        calls = []
        responses = list(oci.pagination.list_call_get_all_results_generator(
            scim_call({1: first, 2: last}, calls), 'response'))
        self.assertEqual(responses, [first, last])
        self.assertEqual(calls, [{}, {'start_index': 2}])

    def check_empty(self, resources):
        data = oci.identity_domains.models.Groups(total_results=0, resources=resources)
        page = oci.Response(200, {'opc-next-page': 'ignored'}, data, None)
        calls = []
        with self.require_scim_support():
            response = oci.pagination.list_call_get_all_results(scim_call({1: page}, calls))
        self.assertEqual(response.data, [])
        self.assertEqual(calls, [{}])

    def test_empty_resource_list_does_not_require_paging_fields(self):
        self.check_empty([])

    def test_empty_result_may_omit_resources_and_paging_fields(self):
        self.check_empty(None)

    def test_single_complete_page_without_optional_paging_fields(self):
        data = oci.identity_domains.models.Groups(
            total_results=1, resources=[oci.identity_domains.models.Group(id='only')])
        page = oci.Response(200, {'opc-next-page': 'ignored'}, data, None)
        calls = []
        with self.require_scim_support():
            response = oci.pagination.list_call_get_all_results(scim_call({1: page}, calls))
        self.assertEqual(response.data, data.resources)
        self.assertEqual(calls, [{}])

    def test_last_page_with_one_remaining_resource_is_not_skipped(self):
        resource = oci.identity_domains.models.Group
        collection = oci.identity_domains.models.Groups
        first = scim_page(collection, resource, ['first', 'second'], 1, 5, 2)
        second = scim_page(collection, resource, ['third', 'fourth'], 3, 5, 2)
        last = scim_page(collection, resource, ['fifth'], 5, 5, 1)
        calls = []
        with self.require_scim_support():
            response = oci.pagination.list_call_get_all_results(
                scim_call({1: first, 3: second, 5: last}, calls))
        self.assertEqual([item.id for item in response.data], ['first', 'second', 'third', 'fourth', 'fifth'])
        self.assertEqual([call.get('start_index', 1) for call in calls], [1, 3, 5])

    def test_explicit_start_index_is_preserved(self):
        collection = oci.identity_domains.models.Users
        resource = oci.identity_domains.models.User
        first = scim_page(collection, resource, ['third'], 3, 4, 1)
        last = scim_page(collection, resource, ['fourth'], 4, 4, 1)
        calls = []
        with self.require_scim_support():
            response = oci.pagination.list_call_get_all_results(
                scim_call({3: first, 4: last}, calls), start_index=3, count=1)
        self.assertEqual([item.id for item in response.data], ['third', 'fourth'])
        self.assertEqual(calls, [{'start_index': 3, 'count': 1}, {'start_index': 4, 'count': 1}])

    def test_identity_domains_list_groups_through_native_http_transport(self):
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        content = private_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption()).decode('ascii')
        signer = oci.signer.Signer(
            tenancy='ocid1.tenancy.oc1..example', user='ocid1.user.oc1..example',
            fingerprint='00:11:22:33:44:55:66:77:88:99:aa:bb:cc:dd:ee:ff',
            private_key_file_location=None, private_key_content=content)
        config = {
            'region': 'us-phoenix-1', 'user': 'ocid1.user.oc1..example',
            'tenancy': 'ocid1.tenancy.oc1..example',
            'fingerprint': '00:11:22:33:44:55:66:77:88:99:aa:bb:cc:dd:ee:ff',
            'key_content': content
        }
        client = oci.identity_domains.IdentityDomainsClient(
            config, 'https://example.com', signer=signer,
            retry_strategy=oci.retry.NoneRetryStrategy())
        calls = []

        def request(method, url, **kwargs):
            self.assertEqual(method, 'GET')
            self.assertEqual(url, 'https://example.com/admin/v1/Groups')
            params = dict(kwargs.get('params') or [])
            self.assertNotIn('page', params)
            calls.append(params)
            index = int(params.get('startIndex', 1))
            self.assertIn(index, (1, 2))
            response = oci._vendor.requests.Response()
            response.status_code = 200
            response.url = url
            response.headers = oci._vendor.requests.structures.CaseInsensitiveDict({
                'content-type': 'application/json', 'opc-request-id': 'request-{}'.format(index)})
            response._content = json.dumps({
                'schemas': ['urn:ietf:params:scim:api:messages:2.0:ListResponse'],
                'Resources': [{'id': 'group-{}'.format(index)}],
                'startIndex': index, 'totalResults': 2, 'itemsPerPage': 1
            }).encode('utf-8')
            return response

        with patch.object(client.base_client.session, 'request', request):
            with self.require_scim_support():
                response = oci.pagination.list_call_get_all_results(client.list_groups, count=1)
        self.assertEqual([group.id for group in response.data], ['group-1', 'group-2'])
        self.assertEqual(len(calls), 2)
        self.assertEqual(int(calls[1]['startIndex']), 2)
        self.assertEqual(response.request_id, 'request-2')

    def test_ordinary_list_pagination_still_uses_page_tokens(self):
        first = oci.Response(200, {'opc-next-page': 'next'}, ['first'], None)
        last = oci.Response(200, {}, ['second'], None)
        calls = []

        def list_items(**kwargs):
            calls.append(kwargs)
            return last if kwargs.get('page') == 'next' else first

        response = oci.pagination.list_call_get_all_results(list_items)
        self.assertEqual(response.data, ['first', 'second'])
        self.assertEqual(calls, [{}, {'page': 'next'}])

    def test_other_collection_with_items_keeps_existing_aggregation(self):
        item = oci.ai_language.models.EndpointSummary(id='endpoint')
        data = oci.ai_language.models.EndpointCollection(items=[item])
        response = oci.pagination.list_call_get_all_results(
            lambda: oci.Response(200, {}, data, None))
        self.assertEqual(response.data, [item])

    def check_dns_collection(self, collection):
        item = oci.dns.models.Record(domain='example.com', rtype='A', rdata='192.0.2.1')
        data = collection(items=[item])
        response = oci.pagination.list_call_get_all_results(
            lambda: oci.Response(200, {}, data, None))
        self.assertIsInstance(response.data, collection)
        self.assertEqual(response.data.items, [item])

    def test_dns_record_collection_keeps_existing_return_type(self):
        self.check_dns_collection(oci.dns.models.RecordCollection)

    def test_dns_rrset_keeps_existing_return_type(self):
        self.check_dns_collection(oci.dns.models.RRSet)

    def test_object_storage_keeps_objects_and_combined_prefixes(self):
        first_item = oci.object_storage.models.ObjectSummary(name='first')
        last_item = oci.object_storage.models.ObjectSummary(name='last')
        first = oci.Response(200, {}, oci.object_storage.models.ListObjects(
            objects=[first_item], prefixes=['a/'], next_start_with='next'), None)
        last = oci.Response(200, {}, oci.object_storage.models.ListObjects(
            objects=[last_item], prefixes=['a/', 'b/']), None)
        calls = []

        def list_objects(**kwargs):
            calls.append(kwargs)
            return last if kwargs.get('start') == 'next' else first

        response = oci.pagination.list_call_get_all_results(list_objects)
        self.assertEqual(response.data.objects, [first_item, last_item])
        self.assertEqual(set(response.data.prefixes), {'a/', 'b/'})
        self.assertEqual(calls, [{}, {'start': 'next'}])


if __name__ == '__main__':
    unittest.main()
