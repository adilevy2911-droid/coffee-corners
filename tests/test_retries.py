"""The forecast download retries when Open-Meteo is briefly down. No real requests are made."""

import pytest
import requests

import fetch_forecasts


def answer(status: int) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    return response


@pytest.fixture
def open_meteo(monkeypatch):
    """Replace the network with a list of planned results, and the waits with a list of seconds."""
    planned, waits = [], []

    def fake_get(*args, **kwargs):
        result = planned.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(fetch_forecasts.requests, "get", fake_get)
    monkeypatch.setattr(fetch_forecasts.time, "sleep", waits.append)
    return planned, waits


@pytest.mark.parametrize("failure", [requests.ReadTimeout(), requests.ConnectionError(), answer(503), answer(429)])
def test_a_brief_failure_is_retried(open_meteo, failure):
    planned, waits = open_meteo
    planned += [failure, answer(200)]
    assert fetch_forecasts.get_with_retries({}).status_code == 200
    assert waits == [10]


def test_gives_up_after_three_attempts(open_meteo):
    planned, waits = open_meteo
    planned += [requests.ReadTimeout() for _ in range(4)]
    with pytest.raises(RuntimeError, match="after 3 attempts"):
        fetch_forecasts.get_with_retries({})
    assert len(planned) == 1  # three used, the fourth never asked for
    assert waits == [10, 20]


def test_a_bad_request_is_not_retried(open_meteo):
    planned, waits = open_meteo
    planned += [answer(400), answer(200)]
    with pytest.raises(requests.HTTPError):
        fetch_forecasts.get_with_retries({})
    assert waits == []
