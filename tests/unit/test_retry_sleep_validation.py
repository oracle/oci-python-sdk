# coding: utf-8
# Copyright (c) 2027, Oracle and/or its affiliates.  All rights reserved.
# This software is dual-licensed to you under the Universal Permissive License (UPL) 1.0 as shown at https://oss.oracle.com/licenses/upl or Apache License 2.0 as shown at http://www.apache.org/licenses/LICENSE-2.0. You may choose either license.

import math

import pytest

from oci.retry import RetryStrategyBuilder
from oci.retry import retry_sleep_utils


@pytest.mark.parametrize('kwargs', [
    {'retry_base_sleep_time_seconds': -1},
    {'retry_base_sleep_time_seconds': math.nan},
    {'retry_base_sleep_time_seconds': math.inf},
    {'retry_exponential_growth_factor': 0},
    {'retry_exponential_growth_factor': -2},
    {'retry_exponential_growth_factor': math.nan},
    {'retry_max_wait_between_calls_seconds': -1},
    {'retry_max_wait_between_calls_seconds': math.inf},
    {'decorrelated_jitter': -1},
    {'decorrelated_jitter': math.nan},
])
def test_retry_strategy_builder_rejects_invalid_sleep_parameters(kwargs):
    with pytest.raises(ValueError):
        RetryStrategyBuilder(**kwargs)


def test_retry_strategy_builder_allows_zero_base_sleep_time():
    builder = RetryStrategyBuilder(retry_base_sleep_time_seconds=0)
    assert builder.retry_base_sleep_time_seconds == 0


@pytest.mark.parametrize('args', [
    (-1, 2, 30, 1),
    (math.nan, 2, 30, 1),
    (1, 0, 30, 1),
    (1, math.inf, 30, 1),
    (1, 2, -30, 1),
    (1, 2, math.nan, 1),
    (1, 2, 30, -1),
])
def test_sleep_utils_reject_invalid_parameters(args):
    with pytest.raises(ValueError):
        retry_sleep_utils.get_exponential_backoff_with_full_jitter_sleep_time(*args)
    with pytest.raises(ValueError):
        retry_sleep_utils.get_exponential_backoff_with_equal_jitter_sleep_time(*args)
    with pytest.raises(ValueError):
        retry_sleep_utils.get_exponential_backoff_with_decorrelated_jitter_sleep_time(*(args + (1,)))


@pytest.mark.parametrize('jitter', [-1, math.nan, math.inf])
def test_decorrelated_jitter_rejects_invalid_jitter(jitter):
    with pytest.raises(ValueError):
        retry_sleep_utils.get_exponential_backoff_with_decorrelated_jitter_sleep_time(1, 2, 30, 1, jitter)


def test_sleep_utils_allow_zero_base_sleep_time():
    assert retry_sleep_utils.get_exponential_backoff_with_full_jitter_sleep_time(0, 2, 30, 1) == 0
    assert retry_sleep_utils.get_exponential_backoff_with_equal_jitter_sleep_time(0, 2, 30, 1) == 0
