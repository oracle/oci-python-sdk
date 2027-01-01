# coding: utf-8
# Copyright (c) 2016, 2026, Oracle and/or its affiliates.  All rights reserved.
# This software is dual-licensed to you under the Universal Permissive License (UPL) 1.0 as shown at https://oss.oracle.com/licenses/upl or Apache License 2.0 as shown at http://www.apache.org/licenses/LICENSE-2.0. You may choose either license.

import math
import random


def _validate_sleep_parameters(base_sleep_time_seconds, exponent_growth_factor, max_wait_between_calls_seconds, attempt, decorrelated_jitter=None):
    parameters = [
        ('base_sleep_time_seconds', base_sleep_time_seconds, False),
        ('exponent_growth_factor', exponent_growth_factor, True),
        ('max_wait_between_calls_seconds', max_wait_between_calls_seconds, False),
        ('attempt', attempt, False),
    ]
    if decorrelated_jitter is not None:
        parameters.append(('decorrelated_jitter', decorrelated_jitter, False))

    for name, value, must_be_positive in parameters:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError('{} must be a finite number'.format(name))
        if must_be_positive and value <= 0:
            raise ValueError('{} must be greater than zero'.format(name))
        if not must_be_positive and value < 0:
            raise ValueError('{} must not be negative'.format(name))


def get_exponential_backoff_with_full_jitter_sleep_time(base_sleep_time_seconds, exponent_growth_factor, max_wait_between_calls_seconds, attempt):
    _validate_sleep_parameters(base_sleep_time_seconds, exponent_growth_factor, max_wait_between_calls_seconds, attempt)
    return random.uniform(0, min(base_sleep_time_seconds * (exponent_growth_factor ** attempt), max_wait_between_calls_seconds))


def get_exponential_backoff_with_equal_jitter_sleep_time(base_sleep_time_seconds, exponent_growth_factor, max_wait_between_calls_seconds, attempt):
    _validate_sleep_parameters(base_sleep_time_seconds, exponent_growth_factor, max_wait_between_calls_seconds, attempt)
    exponential_backoff_sleep = min(base_sleep_time_seconds * (exponent_growth_factor ** attempt), max_wait_between_calls_seconds)
    return (exponential_backoff_sleep / 2.0) + random.uniform(0, exponential_backoff_sleep / 2.0)


def get_exponential_backoff_with_decorrelated_jitter_sleep_time(base_sleep_time_seconds, exponent_growth_factor, max_wait_between_calls_seconds, attempt, decorrelated_jitter):
    _validate_sleep_parameters(base_sleep_time_seconds, exponent_growth_factor, max_wait_between_calls_seconds, attempt, decorrelated_jitter)
    return min(base_sleep_time_seconds * (exponent_growth_factor ** (attempt - 1)) + random.uniform(0, decorrelated_jitter), max_wait_between_calls_seconds)
