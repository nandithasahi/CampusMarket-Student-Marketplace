from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.services.email import BrevoEmailProvider


def test_brevo_email_provider_sends_expected_payload() -> None:
    provider = BrevoEmailProvider(
        api_key="test-key", sender="noreply@campusmarket.app", timeout=3.0
    )
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None

    with patch("app.services.email.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.return_value = mock_resp

        provider.send_email("student@stanford.edu", "Verify", "Token: abc")

        mock_client.post.assert_called_once()
        args, kwargs = mock_client.post.call_args
        assert args[0] == "https://api.brevo.com/v3/smtp/email"
        assert kwargs["headers"]["api-key"] == "test-key"
        assert kwargs["json"]["to"] == [{"email": "student@stanford.edu"}]


def test_brevo_email_provider_propagates_timeout() -> None:
    provider = BrevoEmailProvider(api_key="test-key", sender="noreply@campusmarket.app")
    with patch("app.services.email.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.side_effect = httpx.TimeoutException("timeout")

        with pytest.raises(httpx.TimeoutException):
            provider.send_email("student@stanford.edu", "Verify", "Token: abc")
