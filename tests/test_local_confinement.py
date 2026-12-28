"""forbid_external=True confines local imports to the document's own
directory (or bundle): an untrusted WSDL must not read other files of the
host into the generated spec."""
from __future__ import annotations

import http.server
import io
import json
import os
import threading
import zipfile

import pytest

from spec2openapi import ConversionError, convert_wsdl

CANARY = "CANARY_FIELD"

PRIVATE_XSD = f"""<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
    targetNamespace="urn:p" elementFormDefault="qualified">
  <xs:complexType name="T"><xs:sequence>
    <xs:element name="{CANARY}" type="xs:string"/>
  </xs:sequence></xs:complexType>
</xs:schema>"""

# <xs:include> requires the including schema's own namespace
PRIVATE_INCLUDE_XSD = PRIVATE_XSD.replace('"urn:p"', '"urn:t"')

RELAY_XSD = """<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
    targetNamespace="urn:p" elementFormDefault="qualified">
  <xs:include schemaLocation="{location}"/>
</xs:schema>"""


def _wsdl(schema_ref: str, *, type_ns: str = "urn:p", extra: str = "") -> str:
    return f"""<definitions xmlns="http://schemas.xmlsoap.org/wsdl/"
    xmlns:soap="http://schemas.xmlsoap.org/wsdl/soap/"
    xmlns:t="urn:t" xmlns:q="{type_ns}"
    xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="urn:t">
  {extra}
  <types><xs:schema targetNamespace="urn:t" elementFormDefault="qualified">
    {schema_ref}
    <xs:element name="Req" type="q:T"/>
    <xs:element name="Res" type="xs:string"/>
  </xs:schema></types>
  <message name="i"><part name="b" element="t:Req"/></message>
  <message name="o"><part name="b" element="t:Res"/></message>
  <portType name="P"><operation name="Op">
    <input message="t:i"/><output message="t:o"/></operation></portType>
  <binding name="B" type="t:P">
    <soap:binding transport="http://schemas.xmlsoap.org/soap/http"/>
    <operation name="Op"><soap:operation soapAction=""/>
      <input><soap:body use="literal"/></input>
      <output><soap:body use="literal"/></output></operation></binding>
  <service name="S"><port name="P" binding="t:B">
    <soap:address location="http://example.invalid/"/></port></service>
</definitions>"""


def _importing(location: str) -> str:
    return _wsdl(f'<xs:import namespace="urn:p" schemaLocation="{location}"/>')


def _including(location: str) -> str:
    """zeep rewrites file: URLs in xs:import (and so refuses them), but
    follows them as they are in xs:include."""
    return _wsdl(f'<xs:include schemaLocation="{location}"/>', type_ns="urn:t")


def _zip(members: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in members.items():
            z.writestr(name, text)
    return buf.getvalue()


def _assert_refused(**kwargs) -> None:
    with pytest.raises(ConversionError, match="outside the WSDL's directory") as err:
        convert_wsdl(forbid_external=True, **kwargs)
    assert CANARY not in str(err.value)


def _has_canary(spec: dict) -> bool:
    return CANARY in json.dumps(spec, default=str)


@pytest.fixture
def private(tmp_path):
    """A well-formed schema elsewhere on the host."""
    p = tmp_path / "elsewhere" / "private.xsd"
    p.parent.mkdir()
    p.write_text(PRIVATE_XSD)
    return p


@pytest.fixture
def private_include(private):
    p = private.with_name("private-include.xsd")
    p.write_text(PRIVATE_INCLUDE_XSD)
    return p


@pytest.fixture
def docdir(tmp_path):
    d = tmp_path / "bundle"
    d.mkdir()
    return d


def _write_wsdl(docdir, text: str) -> str:
    p = docdir / "service.wsdl"
    p.write_text(text)
    return str(p)


# -- refused ---------------------------------------------------------------

@pytest.mark.parametrize("wrap", [
    lambda w: {"content": w},
    lambda w: {"files": {"service.wsdl": w}},
    lambda w: {"content": _zip({"service.wsdl": w})},
], ids=["content", "files", "zip"])
@pytest.mark.parametrize("as_url", [False, True], ids=["path", "file-url"])
def test_in_memory_input_cannot_read_host_files(private_include, wrap, as_url):
    location = private_include.as_uri() if as_url else str(private_include)
    _assert_refused(**wrap(_including(location)))


def test_import_is_confined(private):
    _assert_refused(content=_importing(str(private)))


@pytest.mark.parametrize("location", [
    "../elsewhere/private-include.xsd", "ABSOLUTE", "FILE_URL",
])
def test_path_input_cannot_leave_its_directory(private_include, docdir, location):
    location = {"ABSOLUTE": str(private_include),
                "FILE_URL": private_include.as_uri()}.get(location, location)
    _assert_refused(source=_write_wsdl(docdir, _including(location)))


def test_percent_encoded_file_url_cannot_leave(private_include, docdir):
    url = docdir.as_uri() + "/%2e%2e/elsewhere/private-include.xsd"
    _assert_refused(source=_write_wsdl(docdir, _including(url)))


def test_percent_encoded_path_is_not_decoded(private, docdir):
    src = _write_wsdl(docdir, _importing("%2e%2e/elsewhere/private.xsd"))
    with pytest.raises((ConversionError, FileNotFoundError)):
        convert_wsdl(src, forbid_external=True)


def test_symlink_cannot_leave(private, docdir):
    try:
        os.symlink(private, docdir / "link.xsd")
    except OSError:  # pragma: no cover - unprivileged Windows
        pytest.skip("symlinks unavailable")
    _assert_refused(source=_write_wsdl(docdir, _importing("link.xsd")))


def test_sibling_directory_with_same_prefix_is_outside(tmp_path, docdir):
    evil = tmp_path / "bundle-evil"
    evil.mkdir()
    (evil / "private.xsd").write_text(PRIVATE_XSD)
    _assert_refused(
        source=_write_wsdl(docdir, _importing("../bundle-evil/private.xsd")))


def test_wsdl_import_is_confined(tmp_path):
    p = tmp_path / "private.wsdl"
    p.write_text(f"""<definitions xmlns="http://schemas.xmlsoap.org/wsdl/"
        targetNamespace="urn:p"><types>{PRIVATE_XSD}</types></definitions>""")
    _assert_refused(content=_wsdl(
        '<xs:import namespace="urn:p"/>',
        extra=f'<import namespace="urn:p" location="{p}"/>'))


def test_transitive_import_is_confined(private):
    _assert_refused(files={
        "service.wsdl": _importing("relay.xsd"),
        "relay.xsd": RELAY_XSD.format(location=private),
    })


def test_remote_source_cannot_read_host_files(private_include):
    body = _including(private_include.as_uri()).encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            _assert_refused(source=f"http://127.0.0.1:{srv.server_port}/s.wsdl")
        finally:
            srv.shutdown()


def test_refusal_does_not_reveal_whether_the_file_exists(private):
    messages = []
    for loc in (private, private.with_name("missing.xsd")):
        with pytest.raises(ConversionError) as err:
            convert_wsdl(content=_importing(str(loc)), forbid_external=True)
        messages.append(str(err.value).replace(loc.name, "X"))
    assert messages[0] == messages[1]


def test_metadata_pass_is_confined_on_its_own(private, docdir):
    """Facets and docs are scraped by re-reading each schema file after
    zeep; that second read must not rely on zeep having refused first."""
    from spec2openapi.parser import _ConfinedTransport, _load_raw

    inside = docdir / "types.xsd"
    inside.write_text(PRIVATE_XSD)
    transport = _ConfinedTransport(_write_wsdl(docdir, "<x/>"))
    assert _load_raw(str(inside), transport=transport) == PRIVATE_XSD.encode()
    assert _load_raw(str(private), transport=transport) is None


# -- still allowed ---------------------------------------------------------

def test_bundle_subdirectories_and_inner_parent_refs_work():
    spec = convert_wsdl(forbid_external=True, files={
        "service.wsdl": _importing("a/relay.xsd"),
        "a/relay.xsd": RELAY_XSD.format(location="../common/types.xsd"),
        "common/types.xsd": PRIVATE_XSD,
    })
    assert _has_canary(spec)


def test_relative_source_path_works(docdir, monkeypatch):
    (docdir / "types.xsd").write_text(PRIVATE_XSD)
    _write_wsdl(docdir, _importing("types.xsd"))
    monkeypatch.chdir(docdir)
    assert _has_canary(convert_wsdl("service.wsdl", forbid_external=True))


def test_file_url_source_with_sibling_import_works(docdir):
    (docdir / "types.xsd").write_text(PRIVATE_XSD)
    _write_wsdl(docdir, _importing("types.xsd"))
    url = (docdir / "service.wsdl").as_uri()
    assert _has_canary(convert_wsdl(url, forbid_external=True))


def test_default_still_reads_imports_outside(private, docdir):
    src = _write_wsdl(docdir, _importing("../elsewhere/private.xsd"))
    assert _has_canary(convert_wsdl(src))


def test_remote_import_is_still_refused():
    with pytest.raises(ConversionError):
        convert_wsdl(content=_importing("http://127.0.0.1:9/x.xsd"),
                     forbid_external=True)
