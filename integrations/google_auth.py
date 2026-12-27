
"""
SEO Auditor - Google OAuth 2.0 Authentication.

Provides optional Google authentication for:
- Google Analytics 4 (GA4).
- Google Search Console (GSC).

Security features:
- OAuth 2.0 authorization-code flow.
- PKCE using SHA-256 (S256).
- Cryptographically secure state generation.
- OAuth callback state verification.
- Read-only Google API scopes by default.
- Explicit authorization and token exchange.
- Access-token refresh support.
- Token revocation support.
- No automatic browser opening.
- No automatic callback server.
- No automatic credential persistence.
- No authentication requests during import or initialization.
- Injectable transport for offline testing.

This module does not perform Analytics or Search Console reporting.
Those responsibilities belong to their respective integration modules.

Python standard library only.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import (
    parse_qs,
    parse_qsl,
    urlencode,
    urlsplit,
)
from urllib.request import Request, urlopen


# ============================================================
# GOOGLE OAUTH CONSTANTS
# ============================================================

GOOGLE_AUTHORIZATION_URL = (
    "https://accounts.google.com/o/oauth2/v2/auth"
)

GOOGLE_TOKEN_URL = (
    "https://oauth2.googleapis.com/token"
)

GOOGLE_REVOCATION_URL = (
    "https://oauth2.googleapis.com/revoke"
)

DEFAULT_TIMEOUT = 30.0

MAX_RESPONSE_BYTES = 1024 * 1024

MAX_TOKEN_LENGTH = 16_384

MAX_CLIENT_ID_LENGTH = 512

MAX_CLIENT_SECRET_LENGTH = 2048

MAX_AUTHORIZATION_CODE_LENGTH = 4096

MAX_STATE_LENGTH = 512

MAX_ERROR_LENGTH = 500

MAX_SCOPES = 10

MIN_PKCE_VERIFIER_LENGTH = 43

MAX_PKCE_VERIFIER_LENGTH = 128

DEFAULT_GOOGLE_SCOPES = (
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
)

SUPPORTED_GOOGLE_SCOPES = frozenset(
    DEFAULT_GOOGLE_SCOPES
)


# ============================================================
# EXCEPTIONS
# ============================================================

class GoogleAuthError(Exception):
    """Base exception for Google authentication errors."""


class GoogleAuthConfigurationError(GoogleAuthError):
    """Raised when Google OAuth configuration is invalid."""


class GoogleAuthStateError(GoogleAuthError):
    """Raised when OAuth state verification fails."""


class GoogleAuthCallbackError(GoogleAuthError):
    """Raised when an OAuth callback is invalid or unsuccessful."""


class GoogleAuthTokenError(GoogleAuthError):
    """Raised when Google rejects a token request."""


class GoogleAuthTransportError(GoogleAuthError):
    """Raised when a Google authentication request fails."""


class GoogleAuthResponseError(GoogleAuthError):
    """Raised when Google returns an invalid authentication response."""


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _validate_text(
    value: Any,
    field_name: str,
    maximum: int,
) -> str:
    """Validate a non-empty string without accepting header injection."""

    if not isinstance(value, str):

        raise GoogleAuthConfigurationError(
            f"{field_name} must be a string."
        )

    value = value.strip()

    if not value:

        raise GoogleAuthConfigurationError(
            f"{field_name} cannot be empty."
        )

    if len(value) > maximum:

        raise GoogleAuthConfigurationError(
            f"{field_name} exceeds the maximum allowed length."
        )

    if "\r" in value or "\n" in value:

        raise GoogleAuthConfigurationError(
            f"{field_name} contains invalid newline characters."
        )

    return value


def _validate_timeout(
    timeout: float,
) -> float:
    """Validate the HTTP request timeout."""

    if isinstance(timeout, bool) or not isinstance(
        timeout,
        (int, float),
    ):

        raise GoogleAuthConfigurationError(
            "timeout must be a positive number."
        )

    if timeout <= 0 or timeout > 300:

        raise GoogleAuthConfigurationError(
            "timeout must be greater than zero and no more than 300 seconds."
        )

    return float(timeout)


def _validate_scopes(
    scopes: Sequence[str],
) -> tuple[str, ...]:
    """Allow only the explicitly supported read-only Google API scopes."""

    if isinstance(scopes, str) or not isinstance(
        scopes,
        (list, tuple),
    ):

        raise GoogleAuthConfigurationError(
            "scopes must be a list or tuple of Google scope strings."
        )

    if not scopes:

        raise GoogleAuthConfigurationError(
            "At least one Google API scope is required."
        )

    if len(scopes) > MAX_SCOPES:

        raise GoogleAuthConfigurationError(
            f"A maximum of {MAX_SCOPES} scopes is allowed."
        )

    result = []

    seen = set()

    for scope in scopes:

        if not isinstance(scope, str):

            raise GoogleAuthConfigurationError(
                "Every Google scope must be a string."
            )

        scope = scope.strip()

        if scope not in SUPPORTED_GOOGLE_SCOPES:

            raise GoogleAuthConfigurationError(
                f"Unsupported Google API scope: {scope!r}. "
                "Only the configured read-only scopes are permitted."
            )

        if scope in seen:

            raise GoogleAuthConfigurationError(
                f"Duplicate Google API scope: {scope}."
            )

        seen.add(scope)
        result.append(scope)

    return tuple(result)


def _validate_redirect_uri(
    redirect_uri: str,
) -> str:
    """
    Validate an OAuth redirect URI.

    HTTPS redirects are accepted.

    HTTP is accepted only for loopback addresses used by local
    installed applications.
    """

    redirect_uri = _validate_text(
        redirect_uri,
        "redirect_uri",
        2048,
    )

    try:

        parts = urlsplit(
            redirect_uri
        )

        hostname = (
            parts.hostname or ""
        ).casefold()

        port = parts.port

    except ValueError as exc:

        raise GoogleAuthConfigurationError(
            "redirect_uri is malformed."
        ) from exc

    if parts.username or parts.password:

        raise GoogleAuthConfigurationError(
            "redirect_uri cannot contain user credentials."
        )

    if parts.fragment:

        raise GoogleAuthConfigurationError(
            "redirect_uri cannot contain a fragment."
        )

    if not parts.netloc or not hostname:

        raise GoogleAuthConfigurationError(
            "redirect_uri must contain a valid host."
        )

    if parts.scheme == "https":

        pass

    elif parts.scheme == "http":

        if hostname not in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:

            raise GoogleAuthConfigurationError(
                "HTTP redirects are permitted only for loopback addresses."
            )

    else:

        raise GoogleAuthConfigurationError(
            "redirect_uri must use HTTPS or a local HTTP loopback address."
        )

    if port is not None and not 1 <= port <= 65535:

        raise GoogleAuthConfigurationError(
            "redirect_uri contains an invalid port."
        )

    return redirect_uri


def _validate_pkce_verifier(
    verifier: str,
) -> str:
    """Validate an RFC 7636 PKCE code verifier."""

    verifier = _validate_text(
        verifier,
        "code_verifier",
        MAX_PKCE_VERIFIER_LENGTH,
    )

    if not (
        MIN_PKCE_VERIFIER_LENGTH
        <= len(verifier)
        <= MAX_PKCE_VERIFIER_LENGTH
    ):

        raise GoogleAuthConfigurationError(
            "PKCE code verifier must contain between 43 and 128 characters."
        )

    allowed = (
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "abcdefghijklmnopqrstuvwxyz"
        "0123456789-._~"
    )

    if any(
        character not in allowed
        for character in verifier
    ):

        raise GoogleAuthConfigurationError(
            "PKCE code verifier contains unsupported characters."
        )

    return verifier


# ============================================================
# PKCE HELPERS
# ============================================================

def generate_code_verifier() -> str:
    """Generate a cryptographically secure PKCE verifier."""

    verifier = secrets.token_urlsafe(64)

    return _validate_pkce_verifier(
        verifier
    )


def generate_code_challenge(
    verifier: str,
) -> str:
    """Generate an RFC 7636 S256 PKCE challenge."""

    verifier = _validate_pkce_verifier(
        verifier
    )

    digest = hashlib.sha256(
        verifier.encode("ascii")
    ).digest()

    return base64.urlsafe_b64encode(
        digest
    ).rstrip(b"=").decode("ascii")


def generate_oauth_state() -> str:
    """Generate an unpredictable OAuth state value."""

    return secrets.token_urlsafe(32)


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass(frozen=True)
class GoogleOAuthConfig:
    """
    Immutable Google OAuth configuration.

    Supported scopes are deliberately restricted to read-only
    Google Analytics and Search Console access.
    """

    client_id: str

    redirect_uri: str

    scopes: tuple[str, ...] = DEFAULT_GOOGLE_SCOPES

    client_secret: str | None = field(
        default=None,
        repr=False,
    )

    timeout: float = DEFAULT_TIMEOUT

    def __post_init__(self) -> None:

        client_id = _validate_text(
            self.client_id,
            "client_id",
            MAX_CLIENT_ID_LENGTH,
        )

        redirect_uri = _validate_redirect_uri(
            self.redirect_uri
        )

        scopes = _validate_scopes(
            self.scopes
        )

        timeout = _validate_timeout(
            self.timeout
        )

        client_secret = self.client_secret

        if client_secret is not None:

            client_secret = _validate_text(
                client_secret,
                "client_secret",
                MAX_CLIENT_SECRET_LENGTH,
            )

        object.__setattr__(
            self,
            "client_id",
            client_id,
        )

        object.__setattr__(
            self,
            "redirect_uri",
            redirect_uri,
        )

        object.__setattr__(
            self,
            "scopes",
            scopes,
        )

        object.__setattr__(
            self,
            "timeout",
            timeout,
        )

        object.__setattr__(
            self,
            "client_secret",
            client_secret,
        )


# ============================================================
# AUTHORIZATION REQUEST
# ============================================================

@dataclass(frozen=True)
class AuthorizationRequest:
    """
    Details required to complete one OAuth authorization flow.

    The state and verifier must be retained temporarily by the
    application until the matching callback is received.

    Do not log or persist these values unnecessarily.
    """

    authorization_url: str

    state: str = field(
        repr=False,
    )

    code_verifier: str = field(
        repr=False,
    )

    redirect_uri: str

    scopes: tuple[str, ...]


# ============================================================
# TOKEN MODEL
# ============================================================

@dataclass(frozen=True)
class GoogleOAuthToken:
    """
    Google OAuth token response.

    Access and refresh tokens are excluded from the generated
    representation to reduce accidental disclosure in logs.
    """

    access_token: str = field(
        repr=False,
    )

    token_type: str

    expires_in: int

    expires_at: float

    refresh_token: str | None = field(
        default=None,
        repr=False,
    )

    scope: tuple[str, ...] = ()

    @property
    def is_expired(self) -> bool:
        """Return whether the access token has expired."""

        return time.time() >= self.expires_at

    @property
    def expires_in_seconds(self) -> int:
        """Return the remaining access-token lifetime."""

        return max(
            0,
            int(
                self.expires_at - time.time()
            ),
        )


# ============================================================
# HTTP TRANSPORT
# ============================================================

def _safe_error_message(
    message: Any,
) -> str:
    """Normalize an error message without including credentials."""

    if not isinstance(message, str):

        return "Google returned an unspecified authentication error."

    message = " ".join(
        message.split()
    ).strip()

    if not message:

        return "Google returned an unspecified authentication error."

    return message[
        :MAX_ERROR_LENGTH
    ]


def _http_transport(
    url: str,
    headers: dict[str, str],
    payload: bytes,
    timeout: float,
) -> Mapping[str, Any]:
    """Send an explicit request to a fixed Google OAuth endpoint."""

    request = Request(
        url=url,
        data=payload,
        headers=headers,
        method="POST",
    )

    try:

        with urlopen(
            request,
            timeout=timeout,
        ) as response:

            body = response.read(
                MAX_RESPONSE_BYTES + 1
            )

            if len(body) > MAX_RESPONSE_BYTES:

                raise GoogleAuthResponseError(
                    "Google authentication response exceeded the size limit."
                )

            if not body.strip():
                return {}

            try:

                parsed = json.loads(
                    body.decode("utf-8")
                )

            except (
                json.JSONDecodeError,
                UnicodeDecodeError,
            ) as exc:

                raise GoogleAuthResponseError(
                    "Google returned invalid authentication JSON."
                ) from exc

            if not isinstance(parsed, dict):

                raise GoogleAuthResponseError(
                    "Google returned an unexpected authentication response."
                )

            return parsed

    except HTTPError as exc:

        body = exc.read(
            MAX_RESPONSE_BYTES
        )

        try:

            parsed = json.loads(
                body.decode(
                    "utf-8",
                    errors="replace",
                )
            )

        except (
            json.JSONDecodeError,
            TypeError,
            ValueError,
        ):

            parsed = {}

        message = (
            parsed.get("error_description")
            or parsed.get("error")
            or "Google rejected the authentication request."
        )

        message = _safe_error_message(
            message
        )

        if exc.code in {
            400,
            401,
            403,
        }:

            raise GoogleAuthTokenError(
                f"Google OAuth request rejected "
                f"(HTTP {exc.code}): {message}"
            ) from exc

        raise GoogleAuthTransportError(
            f"Google OAuth request failed (HTTP {exc.code})."
        ) from exc

    except URLError as exc:

        raise GoogleAuthTransportError(
            "Could not connect to the Google OAuth service."
        ) from exc

    except TimeoutError as exc:

        raise GoogleAuthTransportError(
            "Google OAuth request timed out."
        ) from exc


# ============================================================
# RESPONSE VALIDATION
# ============================================================

def _parse_token_response(
    response: Mapping[str, Any],
    requested_scopes: tuple[str, ...],
    previous_refresh_token: str | None = None,
) -> GoogleOAuthToken:
    """Validate and normalize a Google OAuth token response."""

    access_token = response.get(
        "access_token"
    )

    if not isinstance(access_token, str) or not access_token.strip():

        raise GoogleAuthResponseError(
            "Google token response did not contain an access token."
        )

    access_token = access_token.strip()

    if len(access_token) > MAX_TOKEN_LENGTH:

        raise GoogleAuthResponseError(
            "Google access token exceeds the allowed size."
        )

    token_type = response.get(
        "token_type",
        "",
    )

    if (
        not isinstance(token_type, str)
        or token_type.casefold() != "bearer"
    ):

        raise GoogleAuthResponseError(
            "Google returned an unsupported token type."
        )

    expires_in = response.get(
        "expires_in"
    )

    if isinstance(expires_in, bool) or not isinstance(
        expires_in,
        int,
    ):

        raise GoogleAuthResponseError(
            "Google returned an invalid token expiration."
        )

    if not 0 < expires_in <= 31_536_000:

        raise GoogleAuthResponseError(
            "Google returned an unsupported token expiration."
        )

    refresh_token = response.get(
        "refresh_token"
    )

    if refresh_token is not None:

        if (
            not isinstance(refresh_token, str)
            or not refresh_token.strip()
            or len(refresh_token) > MAX_TOKEN_LENGTH
        ):

            raise GoogleAuthResponseError(
                "Google returned an invalid refresh token."
            )

        refresh_token = refresh_token.strip()

    else:

        refresh_token = previous_refresh_token

    raw_scope = response.get(
        "scope"
    )

    if raw_scope is None:

        scopes = requested_scopes

    elif isinstance(raw_scope, str):

        scopes = tuple(
            item
            for item in raw_scope.split()
            if item
        )

        if not set(scopes).issubset(
            SUPPORTED_GOOGLE_SCOPES
        ):

            raise GoogleAuthResponseError(
                "Google returned an unexpected API scope."
            )

    else:

        raise GoogleAuthResponseError(
            "Google returned an invalid token scope."
        )

    return GoogleOAuthToken(
        access_token=access_token,
        token_type="Bearer",
        expires_in=expires_in,
        expires_at=time.time() + expires_in,
        refresh_token=refresh_token,
        scope=scopes,
    )


# ============================================================
# GOOGLE OAUTH CLIENT
# ============================================================

class GoogleOAuthClient:
    """
    Google OAuth 2.0 client.

    This client does not open a browser or start a callback server.

    The calling application is responsible for:
    1. Starting an authorization flow.
    2. Opening the returned authorization URL if appropriate.
    3. Receiving the registered redirect callback.
    4. Passing the callback URL back for state verification.
    5. Securely managing returned tokens.

    Example:

        config = GoogleOAuthConfig(
            client_id="YOUR_GOOGLE_CLIENT_ID",
            redirect_uri="http://127.0.0.1:8765/oauth/callback",
            scopes=(
                "https://www.googleapis.com/auth/analytics.readonly",
            ),
        )

        client = GoogleOAuthClient(config)

        request = client.build_authorization_request()

        # The application handles the browser and callback.

        token = client.exchange_authorization_code(
            request,
            callback_url,
        )
    """

    def __init__(
        self,
        config: GoogleOAuthConfig,
        *,
        transport: Callable[..., Mapping[str, Any]] | None = None,
    ) -> None:
        """Initialize the client without external communication."""

        if not isinstance(
            config,
            GoogleOAuthConfig,
        ):

            raise GoogleAuthConfigurationError(
                "config must be a GoogleOAuthConfig instance."
            )

        if transport is not None and not callable(transport):

            raise GoogleAuthConfigurationError(
                "transport must be callable."
            )

        self.config = config

        self._transport = (
            transport
            if transport is not None
            else _http_transport
        )

    # --------------------------------------------------------
    # AUTHORIZATION URL
    # --------------------------------------------------------

    def build_authorization_request(
        self,
        *,
        force_consent: bool = False,
    ) -> AuthorizationRequest:
        """
        Build a Google authorization URL using PKCE.

        No browser is opened and no network request is made.
        """

        if not isinstance(force_consent, bool):

            raise GoogleAuthConfigurationError(
                "force_consent must be a boolean."
            )

        state = generate_oauth_state()

        verifier = generate_code_verifier()

        challenge = generate_code_challenge(
            verifier
        )

        parameters = {
            "client_id": self.config.client_id,
            "redirect_uri": self.config.redirect_uri,
            "response_type": "code",
            "scope": " ".join(
                self.config.scopes
            ),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "include_granted_scopes": "true",
        }

        if force_consent:

            parameters["prompt"] = "consent"

        authorization_url = (
            f"{GOOGLE_AUTHORIZATION_URL}?"
            f"{urlencode(parameters)}"
        )

        return AuthorizationRequest(
            authorization_url=authorization_url,
            state=state,
            code_verifier=verifier,
            redirect_uri=self.config.redirect_uri,
            scopes=self.config.scopes,
        )

    # --------------------------------------------------------
    # CALLBACK VALIDATION
    # --------------------------------------------------------

    def _validate_callback(
        self,
        authorization_request: AuthorizationRequest,
        callback_url: str,
    ) -> str:
        """Validate the callback origin, path, state and authorization code."""

        if not isinstance(
            authorization_request,
            AuthorizationRequest,
        ):

            raise GoogleAuthCallbackError(
                "A valid AuthorizationRequest is required."
            )

        if not isinstance(callback_url, str) or not callback_url.strip():

            raise GoogleAuthCallbackError(
                "The OAuth callback URL is missing."
            )

        try:

            callback = urlsplit(
                callback_url
            )

            expected = urlsplit(
                authorization_request.redirect_uri
            )

            callback_port = callback.port
            expected_port = expected.port

        except ValueError as exc:

            raise GoogleAuthCallbackError(
                "The OAuth callback URL is malformed."
            ) from exc

        callback_host = (
            callback.hostname or ""
        ).casefold()

        expected_host = (
            expected.hostname or ""
        ).casefold()

        if (
            callback.scheme.casefold() != expected.scheme.casefold()
            or callback_host != expected_host
            or callback_port != expected_port
            or callback.path != expected.path
        ):

            raise GoogleAuthCallbackError(
                "OAuth callback does not match the registered redirect URI."
            )

        if callback.fragment:

            raise GoogleAuthCallbackError(
                "OAuth callback cannot contain a URL fragment."
            )

        parameters = parse_qs(
            callback.query,
            keep_blank_values=True,
        )

        returned_states = parameters.get(
            "state",
            [],
        )

        if len(returned_states) != 1:

            raise GoogleAuthStateError(
                "OAuth callback must contain exactly one state value."
            )

        returned_state = returned_states[0]

        if not hmac.compare_digest(
            returned_state,
            authorization_request.state,
        ):

            raise GoogleAuthStateError(
                "OAuth state verification failed."
            )

        errors = parameters.get(
            "error",
            [],
        )

        if errors:

            if len(errors) != 1:

                raise GoogleAuthCallbackError(
                    "OAuth callback contains multiple error values."
                )

            error_description = parameters.get(
                "error_description",
                ["Google authorization was not completed."],
            )[0]

            raise GoogleAuthCallbackError(
                _safe_error_message(
                    error_description
                )
            )

        codes = parameters.get(
            "code",
            [],
        )

        if len(codes) != 1:

            raise GoogleAuthCallbackError(
                "OAuth callback must contain exactly one authorization code."
            )

        code = codes[0]

        if (
            not code
            or len(code) > MAX_AUTHORIZATION_CODE_LENGTH
            or "\r" in code
            or "\n" in code
        ):

            raise GoogleAuthCallbackError(
                "OAuth callback contains an invalid authorization code."
            )

        return code

    # --------------------------------------------------------
    # TOKEN REQUEST
    # --------------------------------------------------------

    def _request_token(
        self,
        parameters: dict[str, str],
    ) -> Mapping[str, Any]:
        """Send a token request to the fixed Google token endpoint."""

        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }

        payload = urlencode(
            parameters
        ).encode("utf-8")

        try:

            response = self._transport(
                GOOGLE_TOKEN_URL,
                headers,
                payload,
                self.config.timeout,
            )

        except GoogleAuthError:

            raise

        except Exception as exc:

            raise GoogleAuthTransportError(
                "Google OAuth token transport failed: "
                f"{type(exc).__name__}."
            ) from exc

        if not isinstance(response, Mapping):

            raise GoogleAuthResponseError(
                "Google returned an invalid token response."
            )

        error = response.get(
            "error"
        )

        if error:

            description = response.get(
                "error_description",
                error,
            )

            raise GoogleAuthTokenError(
                _safe_error_message(
                    description
                )
            )

        return response

    # --------------------------------------------------------
    # AUTHORIZATION CODE EXCHANGE
    # --------------------------------------------------------

    def exchange_authorization_code(
        self,
        authorization_request: AuthorizationRequest,
        callback_url: str,
    ) -> GoogleOAuthToken:
        """
        Exchange a verified OAuth callback code for Google tokens.

        The callback state must match the original authorization request.
        """

        code = self._validate_callback(
            authorization_request,
            callback_url,
        )

        verifier = _validate_pkce_verifier(
            authorization_request.code_verifier
        )

        parameters = {
            "client_id": self.config.client_id,
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": self.config.redirect_uri,
        }

        if self.config.client_secret:

            parameters["client_secret"] = (
                self.config.client_secret
            )

        response = self._request_token(
            parameters
        )

        return _parse_token_response(
            response,
            self.config.scopes,
        )

    # --------------------------------------------------------
    # ACCESS TOKEN REFRESH
    # --------------------------------------------------------

    def refresh_access_token(
        self,
        refresh_token: str,
    ) -> GoogleOAuthToken:
        """
        Obtain a new access token using an explicitly supplied refresh token.

        The caller remains responsible for securely retaining the
        refresh token between application sessions.
        """

        refresh_token = _validate_text(
            refresh_token,
            "refresh_token",
            MAX_TOKEN_LENGTH,
        )

        parameters = {
            "client_id": self.config.client_id,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }

        if self.config.client_secret:

            parameters["client_secret"] = (
                self.config.client_secret
            )

        response = self._request_token(
            parameters
        )

        return _parse_token_response(
            response,
            self.config.scopes,
            previous_refresh_token=refresh_token,
        )

    # --------------------------------------------------------
    # TOKEN REVOCATION
    # --------------------------------------------------------

    def revoke_token(
        self,
        token: str,
    ) -> bool:
        """
        Explicitly request Google to revoke an access or refresh token.

        This operation makes an external request.

        It does not delete a locally stored token. Local token
        cleanup remains the responsibility of the calling application.
        """

        token = _validate_text(
            token,
            "token",
            MAX_TOKEN_LENGTH,
        )

        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }

        payload = urlencode(
            {
                "token": token,
            }
        ).encode("utf-8")

        try:

            response = self._transport(
                GOOGLE_REVOCATION_URL,
                headers,
                payload,
                self.config.timeout,
            )

        except GoogleAuthError:

            raise

        except Exception as exc:

            raise GoogleAuthTransportError(
                "Google token revocation request failed: "
                f"{type(exc).__name__}."
            ) from exc

        if not isinstance(response, Mapping):

            raise GoogleAuthResponseError(
                "Google returned an invalid revocation response."
            )

        return True


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def create_google_oauth_client(
    client_id: str,
    redirect_uri: str,
    *,
    scopes: Sequence[str] = DEFAULT_GOOGLE_SCOPES,
    client_secret: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    transport: Callable[..., Mapping[str, Any]] | None = None,
) -> GoogleOAuthClient:
    """Create a Google OAuth client without making network requests."""

    config = GoogleOAuthConfig(
        client_id=client_id,
        redirect_uri=redirect_uri,
        scopes=tuple(scopes),
        client_secret=client_secret,
        timeout=timeout,
    )

    return GoogleOAuthClient(
        config,
        transport=transport,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "GOOGLE_AUTHORIZATION_URL",
    "GOOGLE_TOKEN_URL",
    "GOOGLE_REVOCATION_URL",
    "DEFAULT_TIMEOUT",
    "DEFAULT_GOOGLE_SCOPES",
    "SUPPORTED_GOOGLE_SCOPES",
    "GoogleAuthError",
    "GoogleAuthConfigurationError",
    "GoogleAuthStateError",
    "GoogleAuthCallbackError",
    "GoogleAuthTokenError",
    "GoogleAuthTransportError",
    "GoogleAuthResponseError",
    "GoogleOAuthConfig",
    "AuthorizationRequest",
    "GoogleOAuthToken",
    "GoogleOAuthClient",
    "generate_code_verifier",
    "generate_code_challenge",
    "generate_oauth_state",
    "create_google_oauth_client",
]
