"""OpenAPI catalog coverage — Swagger is the live frontend contract."""
import re
from pathlib import Path

from django.urls import reverse
from drf_spectacular.generators import SchemaGenerator

from freightbase.urls_docs import SCHEMA_API_MODULES

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_INCLUDE_RE = re.compile(r'include\(\s*"([^"]+)"')

_PUBLIC_PATHS = (
    "/api/v1/auth/register/",
    "/api/v1/auth/resolve/",
    "/api/v1/auth/otp/request/",
    "/api/v1/auth/otp/verify/",
    "/api/v1/auth/onboarding/complete/",
    "/api/v1/plans/",
)

_TENANT_PATHS = (
    "/api/v1/auth/login/",
    "/api/v1/auth/handoff/",
    "/api/v1/auth/team/",
    "/api/v1/trips/",
    "/api/v1/clearance-files/",
    "/api/v1/cash-requests/",
)


def _includes(filename: str) -> set[str]:
    text = (_BACKEND_ROOT / "freightbase" / filename).read_text()
    return set(_INCLUDE_RE.findall(text))


def _generate_schema():
    generator = SchemaGenerator(urlconf="freightbase.urls_docs")
    return generator.get_schema(request=None, public=True)


def test_docs_and_schema_reverse_on_both_urlconfs():
    assert reverse("schema", urlconf="freightbase.urls_public") == "/api/schema/"
    assert reverse("swagger-ui", urlconf="freightbase.urls_public") == "/api/docs/"
    assert reverse("schema", urlconf="freightbase.urls") == "/api/schema/"
    assert reverse("swagger-ui", urlconf="freightbase.urls") == "/api/docs/"


def test_schema_catalog_covers_live_api_includes():
    live = _includes("urls.py") | _includes("urls_public.py")
    assert live == set(SCHEMA_API_MODULES)


def test_schema_catalog_has_public_and_tenant_paths():
    schema = _generate_schema()
    paths = schema["paths"]
    for path in _PUBLIC_PATHS + _TENANT_PATHS:
        assert path in paths, f"missing from OpenAPI catalog: {path}"


def test_schema_catalog_has_no_duplicate_path_methods():
    """Overlapping public/tenant auth routes must appear once in the catalog."""
    schema = _generate_schema()
    seen = []
    for path, operations in schema["paths"].items():
        for method in operations:
            if method.startswith("x-") or method in ("parameters", "servers", "summary", "description"):
                continue
            key = (path, method.lower())
            assert key not in seen, f"duplicate OpenAPI operation: {method.upper()} {path}"
            seen.append(key)
    assert seen, "schema contained no operations"


def test_schema_documents_jwt_bearer():
    schema = _generate_schema()
    schemes = (schema.get("components") or {}).get("securitySchemes") or {}
    assert "jwtAuth" in schemes
