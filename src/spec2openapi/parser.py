"""WSDL parsing built on zeep.

Extracts SOAP operations, endpoints, headers, faults, documentation and XSD
facets (from all schema documents, including xsd:import-ed ones) into a
plain intermediate model consumed by the OpenAPI generator.
"""
from __future__ import annotations

import dataclasses
import io
import logging
import math
import os
import tempfile
import zipfile
from typing import Any
from urllib.parse import urlparse
from urllib.request import url2pathname

from lxml import etree
from zeep import Client, Settings
from zeep.transports import Transport
from zeep.wsdl.bindings.soap import Soap12Binding, SoapBinding

from .errors import ConversionError

logger = logging.getLogger("spec2openapi")

XSD_NS = "http://www.w3.org/2001/XMLSchema"
WSDL_NS = "http://schemas.xmlsoap.org/wsdl/"


class UnsupportedWsdlError(ConversionError):
    """Raised in strict mode when an operation cannot be converted."""


@dataclasses.dataclass
class ParsedFault:
    name: str
    element: Any | None  # zeep Element of the fault detail, if resolvable


@dataclasses.dataclass
class ParsedHeader:
    part: str
    element: Any  # zeep Element


@dataclasses.dataclass
class ParsedOperation:
    name: str
    op_id: str  # unique OpenAPI operationId (may differ on collisions)
    service: str
    port: str
    soap_action: str
    soap_version: str  # "1.1" | "1.2"
    style: str  # "document" | "rpc"
    endpoint: str
    documentation: str | None
    input_element: Any  # zeep xsd Element (wrapper)
    output_element: Any | None
    headers: list[ParsedHeader]
    faults: list[ParsedFault]


@dataclasses.dataclass
class XsdMeta:
    """Metadata zeep does not expose, scraped from the raw schema XML."""

    # (namespace, simpleType name) -> JSON-Schema-ready facet dict
    facets: dict[tuple[str, str], dict[str, Any]]
    # (namespace, container name) -> documentation  (types and global elements)
    type_docs: dict[tuple[str, str], str]
    # (namespace, container name, child element name) -> documentation
    child_docs: dict[tuple[str, str, str], str]
    # (namespace, head element) -> [(namespace, member element), ...]
    # (zeep drops @substitutionGroup entirely)
    substitutions: dict[tuple[str, str], list[tuple[str, str]]] = (
        dataclasses.field(default_factory=dict))
    # global elements declared abstract="true" (zeep drops @abstract too)
    abstract_elements: set[tuple[str, str]] = (
        dataclasses.field(default_factory=set))
    # every named simpleType/complexType/global element: a qname declared
    # here with no entry in a table has none - it must not borrow a
    # same-named entry from another namespace
    named_types: set[tuple[str, str]] = (
        dataclasses.field(default_factory=set))
    # (namespace, name) -> named <simpleType> node across every schema
    # document, for following a restriction's base (anonymous types too)
    simple_types: dict[tuple[str, str], etree._Element] = (
        dataclasses.field(default_factory=dict))


@dataclasses.dataclass
class ParsedWsdl:
    source: str
    name: str
    documentation: str | None
    operations: list[ParsedOperation]
    xsd_meta: XsdMeta
    skipped: list[tuple[str, str]]  # (operation, reason)
    # zeep Schema — lets the generator resolve substitution-group members
    schema: Any = None


# ---------------------------------------------------------------------------
# raw XML scraping (facets + documentation)
# ---------------------------------------------------------------------------

# WSDL/XSD documents are untrusted input: never resolve entities, load DTDs,
# or touch the network while parsing (fetching is done explicitly upstream).
_SAFE_XML = etree.XMLParser(
    resolve_entities=False, load_dtd=False, no_network=True, huge_tree=False
)


def _safe_xml_parser(huge_tree: bool) -> etree.XMLParser:
    """The metadata scrapers below (facets, documentation) used to parse
    with _SAFE_XML unconditionally, ignoring whatever huge_tree the
    caller passed to parse_wsdl — so a document only parseable with
    huge_tree=True (the same document zeep's own client parses
    successfully) silently lost its facets/docs instead of scraping them
    (#141 C). Reuse the shared instance for the common (False) case."""
    if huge_tree:
        return etree.XMLParser(resolve_entities=False, load_dtd=False,
                               no_network=True, huge_tree=True)
    return _SAFE_XML


def _local_path(location: str) -> str | None:
    """The real path a location names on this host; None if it is remote."""
    parts = urlparse(location)
    if parts.scheme in ("http", "https"):
        return None
    if parts.scheme == "file":
        location = url2pathname(parts.path)
    return os.path.realpath(os.path.expanduser(location))


class _ConfinedTransport(Transport):
    """Loads the source document and local files under its directory only.

    zeep's own forbid_external refuses http(s) imports but reads any local
    path, so an untrusted WSDL could pull other schema files of the host
    into the generated spec. Every document zeep loads comes through here."""

    def __init__(self, source: str) -> None:
        super().__init__()
        self._source = source
        path = _local_path(source)
        self._root = None if path is None else os.path.dirname(path)

    def load(self, url):
        url = str(url)
        path = _local_path(url)
        if url == self._source:
            if path is None:
                return super().load(url)
        elif path is None or not self._contains(path):
            # the name only: neither the resolved path nor whether the
            # file exists is for the document's author to learn
            name = url.replace("\\", "/").rsplit("/", 1)[-1]
            raise ConversionError(
                f"import of '{name}' refused: it is outside the WSDL's "
                "directory (forbid_external)"
            )
        with open(path, "rb") as f:
            return f.read()

    def _contains(self, path: str) -> bool:
        if self._root is None:
            return False
        root = os.path.normcase(self._root)
        try:
            return os.path.commonpath([root, os.path.normcase(path)]) == root
        except ValueError:  # different drives on Windows
            return False


def _load_raw(location: str, *, transport: Transport | None = None
              ) -> bytes | None:
    """The document's bytes, or None. Pass the transport to hold the read
    to its confinement."""
    try:
        if transport is not None:
            return transport.load(location)
        if os.path.exists(location):
            with open(location, "rb") as f:
                return f.read()
        if location.startswith(("http://", "https://")):
            return Transport().load(location)
    except Exception as exc:  # pragma: no cover - network/IO edge
        logger.debug("could not fetch %s for metadata: %s", location, exc)
    return None


def _doc_text(node: etree._Element) -> str | None:
    doc = node.find(f"{{{XSD_NS}}}annotation/{{{XSD_NS}}}documentation")
    if doc is not None and doc.text and doc.text.strip():
        return " ".join(doc.text.split())
    return None


# facets whose value is a numeric bound (minInclusive/etc.) -> the JSON
# Schema keyword it becomes. Cast is picked dynamically from the
# restriction's base type (see _simple_type_facets): int for an
# integer base (exact, no float precision loss for e.g. int64 bounds),
# float otherwise.
_BOUND_FACET_MAP = {
    "minInclusive": "minimum",
    "maxInclusive": "maximum",
    "minExclusive": "exclusiveMinimumValue",
    "maxExclusive": "exclusiveMaximumValue",
}

# xs: base type local names whose lexical values are exact integers /
# floating-point numbers; anything else (string, date, boolean, a
# reference to another named simpleType, ...) is left as text.
_XSD_INTEGER_BASES = frozenset({
    "integer", "int", "long", "short", "byte",
    "nonNegativeInteger", "nonPositiveInteger",
    "positiveInteger", "negativeInteger",
    "unsignedLong", "unsignedInt", "unsignedShort", "unsignedByte",
})
_XSD_NUMBER_BASES = frozenset({"decimal", "float", "double"})
# XSD's builtin list types: their length facets count items
_XSD_LIST_BASES = frozenset({"NMTOKENS", "IDREFS", "ENTITIES"})


def _coerce_enum_value(raw: str, kind: str) -> Any:
    """Convert an enumeration's lexical value toward its restriction's
    base type; keep the original text when it doesn't parse as that type
    (a garbage/mismatched XSD value must not crash the parser — the
    original text stays available for a human to fix) (#141 A7)."""
    if kind == "integer":
        try:
            return int(raw)
        except ValueError:
            return raw
    if kind == "number":
        try:
            return float(raw)
        except ValueError:
            return raw
    if kind == "boolean":
        low = raw.strip()
        if low in ("true", "1"):
            return True
        if low in ("false", "0"):
            return False
    return raw


def _anchor_pattern(pattern: str) -> str:
    """XSD pattern facets implicitly match the *whole* lexical value (the
    XSD regex language has no start/end-of-string metacharacters of its
    own — the entire pattern is always a full match). JSON Schema's
    'pattern' keyword follows ECMA-262 and is an unanchored *search* by
    default, so copying an XSD pattern verbatim silently accepts values
    that only partially match (e.g. "xxAAxx" against "[A-Z]{2}") (#141
    C). Wrapping in a non-capturing group + ^...$ restores XSD's
    full-match semantics; this is safe to apply unconditionally since a
    literal '^'/'$' has no special meaning as an XSD pattern anchor."""
    return f"^(?:{pattern})$"


def _facets_from_restriction(
        st: etree._Element,
        simple_types: dict[tuple[str, str], etree._Element] | None = None,
) -> dict[str, Any]:
    """xsd:simpleType node -> JSON Schema facet fragment (3.0 flavored),
    following its restriction chain exactly as an anonymous type does."""
    if st.find(f"{{{XSD_NS}}}restriction") is None:
        return {}
    return _simple_type_facets(st, simple_types or {})[0]


def _named_simple_type(
        simple_types: dict[tuple[str, str], etree._Element],
        qname: tuple[str, str]) -> etree._Element | None:
    """A named simpleType by exact qname, or None. No fallback to a
    no-namespace declaration of the same name: that is an unrelated type
    unless it was chameleon-included, which the scanned documents cannot
    tell - an unresolved base takes the kind zeep resolved instead."""
    return simple_types.get(qname)


def _simple_type_facets(
        st: etree._Element,
        simple_types: dict[tuple[str, str], etree._Element],
        fallback_kind: str = "string",
        _depth: int = 0) -> tuple[dict[str, Any], str]:
    """(facets, kind) of a <simpleType>, following its restriction chain:
    the base's facets first, then its own, which narrow them (an XSD
    restriction inherits its base's facets). The base is the `base`
    attribute or an inner <simpleType>. kind is "integer" / "number" /
    "string" from the XSD builtin, or "list" - list length facets count
    items, not characters, so they are dropped from the string schema. A
    base outside the scanned documents (xsd:include merges them into the
    includer, so zeep lists no location for them) takes `fallback_kind`,
    the kind zeep resolved, so enum values agree with the schema type."""
    if _depth > 16:  # cycle / runaway guard
        return {}, "string"
    restriction = st.find(f"{{{XSD_NS}}}restriction")
    if restriction is None:
        kind = "list" if st.find(f"{{{XSD_NS}}}list") is not None else "string"
        return {}, kind
    base_facets: dict[str, Any] = {}
    kind = "string"
    base = restriction.get("base")
    if base:
        resolved = _resolve_qname_ref(base, restriction)
        if resolved is not None and resolved[0] == XSD_NS:
            local = resolved[1]
            kind = ("list" if local in _XSD_LIST_BASES
                    else "boolean" if local == "boolean"
                    else "integer" if local in _XSD_INTEGER_BASES
                    else "number" if local in _XSD_NUMBER_BASES
                    else "string")
        elif resolved is not None:
            base_st = _named_simple_type(simple_types, resolved)
            if base_st is not None:
                base_facets, kind = _simple_type_facets(
                    base_st, simple_types, fallback_kind, _depth + 1)
            else:
                kind = fallback_kind
    else:
        inner = restriction.find(f"{{{XSD_NS}}}simpleType")
        if inner is not None:
            base_facets, kind = _simple_type_facets(
                inner, simple_types, fallback_kind, _depth + 1)
        else:
            kind = fallback_kind
    own = _own_facets(restriction, "string" if kind == "list" else kind)
    facets = dict(base_facets)
    # a bound this step sets replaces the inherited one, flag included
    for bound, flag in (("minimum", "exclusiveMinimum"),
                        ("maximum", "exclusiveMaximum")):
        if bound in own and flag not in own:
            facets.pop(flag, None)
    # patterns of different derivation steps all apply (XSD ANDs them)
    if "pattern" in base_facets and "pattern" in own:
        own = {**own, "pattern":
               f"(?={base_facets['pattern']}){own['pattern']}"}
    facets.update(own)
    if kind == "list":
        for key in ("minLength", "maxLength"):
            facets.pop(key, None)
    return facets, kind


def _own_facets(restriction: etree._Element, kind: str) -> dict[str, Any]:
    """The facets a <restriction> declares itself, coerced to `kind`."""
    out: dict[str, Any] = {}
    enums: list[Any] = []
    seen: set[tuple[str, Any]] = set()
    for e in restriction.findall(f"{{{XSD_NS}}}enumeration"):
        if e.get("value") is None:
            continue
        value = _coerce_enum_value(e.get("value"), kind)
        # "true"/"1" and "1"/"01" are one value: enum items are unique
        key = (type(value).__name__, value)
        if key not in seen:
            seen.add(key)
            enums.append(value)
    # INF/NaN (xsd:float/double) have no JSON form: drop the enumeration
    # rather than emit invalid JSON or a value nothing can equal
    if enums and not any(isinstance(v, float) and not math.isfinite(v)
                         for v in enums):
        out["enum"] = enums
    patterns: list[str] = []
    bound_cast = int if kind == "integer" else float
    for facet in restriction:
        if not isinstance(facet.tag, str):
            continue
        local = etree.QName(facet).localname
        value = facet.get("value")
        if value is None:
            continue
        if local == "length":
            try:
                out["minLength"] = out["maxLength"] = int(value)
            except ValueError:
                pass
        elif local == "fractionDigits":
            # not multipleOf: 10**-n is inexact in binary floating point,
            # so validators reject valid values (0.07 against 0.01)
            try:
                digits = int(value)
                if digits > 0:
                    out["x-fractionDigits"] = digits
            except ValueError:
                pass
        elif local == "pattern":
            # keep the key where the first pattern stood (stable output)
            out.setdefault("pattern", None)
            patterns.append(value)
        elif local in ("minLength", "maxLength"):
            try:
                out[local] = int(value)
            except ValueError:
                pass
        elif local in _BOUND_FACET_MAP:
            # minimum/maximum are numeric-only JSON Schema keywords: a
            # value that doesn't parse as a number is dropped exactly as
            # before, never smuggled through as a string (which would be
            # schema-invalid, unlike an enum value of the same shape)
            key = _BOUND_FACET_MAP[local]
            try:
                bound = bound_cast(value)
                # an INF/NaN bound is no bound in JSON (INF is unbounded)
                if isinstance(bound, float) and not math.isfinite(bound):
                    continue
                out[key] = bound
            except ValueError:
                pass
    # patterns in one restriction step are alternatives (XSD ORs them)
    if len(patterns) == 1:
        out["pattern"] = _anchor_pattern(patterns[0])
    elif patterns:
        out["pattern"] = _anchor_pattern(
            "|".join(f"(?:{p})" for p in patterns))
    # OpenAPI 3.0 exclusive bounds are boolean flags on minimum/maximum
    if "exclusiveMinimumValue" in out:
        out["minimum"] = out.pop("exclusiveMinimumValue")
        out["exclusiveMinimum"] = True
    if "exclusiveMaximumValue" in out:
        out["maximum"] = out.pop("exclusiveMaximumValue")
        out["exclusiveMaximum"] = True
    return out


def _resolve_qname_ref(value: str, node: etree._Element
                       ) -> tuple[str, str] | None:
    """Resolve a QName attribute value ('tns:payment') via the node's
    in-scope namespace map."""
    prefix, sep, local = value.rpartition(":")
    if not sep:
        return (node.nsmap.get(None) or "", value)
    ns = node.nsmap.get(prefix)
    return None if ns is None else (ns, local)


def _simple_type_index(roots: list[etree._Element]
                       ) -> dict[tuple[str, str], etree._Element]:
    """(namespace, name) -> named xsd:simpleType across every schema
    document, so a restriction can follow a base declared elsewhere."""
    index: dict[tuple[str, str], etree._Element] = {}
    for root in roots:
        for schema in root.iter(f"{{{XSD_NS}}}schema"):
            tns = schema.get("targetNamespace", "")
            for st in schema.findall(f"{{{XSD_NS}}}simpleType[@name]"):
                index.setdefault((tns, st.get("name")), st)
    return index


def _scan_schema_root(
        root: etree._Element, meta: XsdMeta,
        simple_types: dict[tuple[str, str], etree._Element] | None = None,
) -> None:
    for schema in root.iter(f"{{{XSD_NS}}}schema"):
        tns = schema.get("targetNamespace", "")
        # global elements: substitution-group membership + abstract flags
        for el in schema.findall(f"{{{XSD_NS}}}element"):
            ename = el.get("name")
            if not ename:
                continue
            if el.get("abstract") in ("true", "1"):
                meta.abstract_elements.add((tns, ename))
            sg = el.get("substitutionGroup")
            if sg:
                head = _resolve_qname_ref(sg, el)
                if head:
                    members = meta.substitutions.setdefault(head, [])
                    if (tns, ename) not in members:
                        members.append((tns, ename))
        # named simple types: facets + docs
        for st in schema.findall(f"{{{XSD_NS}}}simpleType[@name]"):
            key = (tns, st.get("name"))
            meta.named_types.add(key)
            facets = _facets_from_restriction(st, simple_types)
            doc = _doc_text(st)
            if doc:
                meta.type_docs.setdefault(key, doc)
            if facets:
                meta.facets.setdefault(key, dict(facets))
        # named complex types and global elements: docs (own + children)
        for container_tag in ("complexType", "element"):
            for node in schema.findall(f"{{{XSD_NS}}}{container_tag}[@name]"):
                cname = node.get("name")
                meta.named_types.add((tns, cname))
                doc = _doc_text(node)
                if doc:
                    meta.type_docs.setdefault((tns, cname), doc)
                for child in node.iter(f"{{{XSD_NS}}}element"):
                    if child is node or not child.get("name"):
                        continue
                    cdoc = _doc_text(child)
                    if cdoc:
                        meta.child_docs.setdefault(
                            (tns, cname, child.get("name")), cdoc
                        )


_ANONYMOUS_HOOK_INSTALLED = False


def install_anonymous_type_hook() -> bool:
    """Mark each anonymous simpleType with the <simpleType> node that
    declares it (attribute `_s2o_simple_node`); True once installed.

    zeep names an anonymous simpleType after its element, so its qname can
    equal a named type's and the raw-XML metadata cannot tell them apart by
    name (#161). zeep's SchemaVisitor still has the node while it parses;
    this wraps its simpleType dispatch to carry the node onto the resolved
    type. zeep's behaviour is unchanged. The dispatch table is private API:
    if a zeep release changes it, the hook stays off and conversion falls
    back to the name lookup (a test pins the hook)."""
    global _ANONYMOUS_HOOK_INSTALLED
    if _ANONYMOUS_HOOK_INSTALLED:
        return True
    try:
        from zeep.xsd import visitor as zv
        from zeep.xsd.types.unresolved import UnresolvedCustomType

        table = zv.SchemaVisitor.visitors
        schema_tag, simple_tag = zv.tags.schema, zv.tags.simpleType
        original = table[simple_tag]
    except (ImportError, AttributeError, KeyError, TypeError):
        return False

    def visit_simple_type(self, node, parent):
        xsd_type = original(self, node, parent)
        if (parent.tag != schema_tag
                and isinstance(xsd_type, UnresolvedCustomType)):
            resolve = xsd_type.resolve

            def resolve_marked():
                resolved = resolve()
                resolved._s2o_simple_node = node
                return resolved

            xsd_type.resolve = resolve_marked
        return xsd_type

    table[simple_tag] = visit_simple_type
    zv.SchemaVisitor.visit_simple_type = visit_simple_type
    _ANONYMOUS_HOOK_INSTALLED = True
    return True


def _collect_xsd_meta(client: Client, source: str,
                      *, transport: Transport | None = None,
                      huge_tree: bool = False) -> XsdMeta:
    meta = XsdMeta(facets={}, type_docs={}, child_docs={})
    locations: list[str] = []
    try:
        for entry in client.wsdl.types.documents.values():
            docs = entry if isinstance(entry, list) else [entry]
            for d in docs:
                loc = getattr(d, "_location", None)
                if loc and loc not in locations:
                    locations.append(loc)
    except Exception as exc:  # pragma: no cover
        logger.debug("schema document introspection failed: %s", exc)
    if source not in locations:
        locations.append(source)
    parser = _safe_xml_parser(huge_tree)
    roots: list[etree._Element] = []
    for loc in locations:
        # imported locations are attacker-controllable: under
        # forbid_external they go through the confined transport again
        raw = _load_raw(loc, transport=transport)
        if not raw:
            continue
        try:
            roots.append(etree.fromstring(raw, parser=parser))
        except Exception:
            continue
    simple_types = _simple_type_index(roots)
    meta.simple_types = simple_types
    for root in roots:
        _scan_schema_root(root, meta, simple_types)
    # transitive closure: a member of a member substitutes the outer head
    changed = True
    while changed:
        changed = False
        for head, members in meta.substitutions.items():
            for m in list(members):
                for mm in meta.substitutions.get(m, ()):
                    if mm != head and mm not in members:
                        members.append(mm)
                        changed = True
    return meta


def _extract_wsdl_docs(source: str, *, huge_tree: bool = False
                       ) -> tuple[str | None, dict[str, str]]:
    raw = _load_raw(source)
    if not raw:
        return None, {}
    try:
        tree = etree.fromstring(raw, parser=_safe_xml_parser(huge_tree))
    except Exception:
        return None, {}
    ns = {"wsdl": WSDL_NS}
    svc_doc = None
    node = tree.find("wsdl:documentation", ns)
    if node is not None and node.text:
        svc_doc = node.text.strip()
    op_docs: dict[str, str] = {}
    for opel in tree.findall(".//wsdl:portType/wsdl:operation", ns):
        doc = opel.find("wsdl:documentation", ns)
        if doc is not None and doc.text and opel.get("name"):
            op_docs[opel.get("name")] = doc.text.strip()
    return svc_doc, op_docs


# ---------------------------------------------------------------------------
# operation extraction
# ---------------------------------------------------------------------------


def _extract_headers(op: Any) -> list[ParsedHeader]:
    headers: list[ParsedHeader] = []
    header = getattr(op.input, "header", None) if op.input else None
    if header is None:
        return headers
    try:
        for pname, pel in header.type.elements:
            headers.append(ParsedHeader(part=pname, element=pel))
    except Exception as exc:
        logger.warning("could not resolve soap:header of %s: %s",
                       getattr(op, "name", "?"), exc)
    return headers


def _extract_faults(op: Any) -> list[ParsedFault]:
    faults: list[ParsedFault] = []
    fault_messages = getattr(op.abstract, "fault_messages", None) or {}
    for fname, fmsg in fault_messages.items():
        element = None
        for part in (getattr(fmsg, "parts", None) or {}).values():
            element = getattr(part, "element", None)
            if element is not None:
                break
        faults.append(ParsedFault(name=fname, element=element))
    return faults


_BUNDLE_SIZE_CAP = 256 * 1024 * 1024  # total uncompressed bytes


def _size_cap_error() -> ConversionError:
    return ConversionError(
        f"bundle exceeds the {_BUNDLE_SIZE_CAP // (1024 * 1024)} MB "
        "uncompressed size cap"
    )


def _unsafe_name_error(name: str) -> ConversionError:
    return ConversionError(
        f"unsafe bundle member name '{name}' (absolute paths and "
        "'..' segments are not allowed)"
    )


def _check_bundle_names(members: dict[str, bytes]) -> None:
    total = 0
    for name, data in members.items():
        # check the normalized name: _parse_bundle joins backslash-normalized
        # names, so '\tmp\x' becomes the absolute '/tmp/x' at write time
        norm = name.replace("\\", "/")
        parts = norm.split("/")
        if os.path.isabs(norm) or ".." in parts or not parts[-1]:
            raise _unsafe_name_error(name)
        total += len(data)
    if total > _BUNDLE_SIZE_CAP:
        raise _size_cap_error()


def _resolve_entry(members: dict[str, bytes], entry: str | None) -> str:
    if entry is not None:
        if entry not in members:
            names = ", ".join(sorted(members)[:10])
            raise ConversionError(
                f"bundle entry '{entry}' not found (members: {names})"
            )
        return entry
    wsdls = [n for n in members if n.lower().endswith(".wsdl")]
    if len(wsdls) == 1:
        return wsdls[0]
    if not wsdls:
        raise ConversionError(
            "bundle has no .wsdl member; pass entry= to name the "
            "document to convert"
        )
    raise ConversionError(
        f"bundle has multiple .wsdl members ({', '.join(sorted(wsdls))}); "
        "pass entry= to choose one"
    )


def _zip_members(fh: Any) -> dict[str, bytes]:
    """Read an archive into memory under the uncompressed-size cap.

    The cap is enforced *while* decompressing, not after: a zip bomb must
    be refused without ever allocating the memory the cap bounds."""
    members: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(fh) as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            if sum(i.file_size for i in infos) > _BUNDLE_SIZE_CAP:
                raise _size_cap_error()  # fast reject on declared sizes
            budget = _BUNDLE_SIZE_CAP
            for info in infos:
                with zf.open(info) as member:
                    # one byte past the budget: a header understating
                    # file_size must not smuggle a larger payload through
                    data = member.read(budget + 1)
                if len(data) > budget:
                    raise _size_cap_error()
                budget -= len(data)
                members[info.filename] = data
    except zipfile.BadZipFile as exc:
        raise ConversionError(f"could not read zip archive: {exc}") from exc
    return members


def _parse_bundle(members: dict[str, bytes], entry: str, label: str,
                  **kwargs: Any) -> ParsedWsdl:
    """Materialize an in-memory bundle under a temp dir so the whole
    pipeline (zeep import resolution, raw-XML metadata scraping) runs on
    real file locations, then relabel the temp path."""
    _check_bundle_names(members)
    with tempfile.TemporaryDirectory(prefix="spec2openapi-") as td:
        root = os.path.realpath(td)
        for name, data in members.items():
            path = os.path.join(td, name.replace("\\", "/"))
            # belt and braces: whatever the name looked like, refuse to
            # write anywhere but inside the temp dir
            resolved = os.path.realpath(path)
            if resolved == root or os.path.commonpath([root, resolved]) != root:
                raise _unsafe_name_error(name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        parsed = _parse_wsdl_location(os.path.join(td, entry), **kwargs)
    parsed.source = label
    return parsed


def _as_bytes(value: Any, what: str) -> bytes:
    if isinstance(value, str):
        return value.encode("utf-8")
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    raise ConversionError(
        f"{what} must be str or bytes, got {type(value).__name__}"
    )


def parse_wsdl(
    source: str | os.PathLike | None = None,
    *,
    content: str | bytes | None = None,
    files: dict[str, str | bytes] | None = None,
    entry: str | None = None,
    service: str | None = None,
    port: str | None = None,
    prefer_soap12: bool = False,
    strict: bool = False,
    forbid_external: bool = False,
    huge_tree: bool = False,
) -> ParsedWsdl:
    """Parse a WSDL into the intermediate model.

    Input is exactly one of:
      source  — file path, http(s) URL, or path to a zip bundle
      content — the document itself as str/bytes (zip bytes are detected
                and treated as a bundle)
      files   — an in-memory bundle {relative-name: str|bytes}; relative
                imports resolve within it

    entry names the document to convert inside a bundle; when the bundle
    holds exactly one .wsdl it is auto-detected.

    Supports document/literal and rpc/literal SOAP bindings; operations
    that cannot be represented are skipped (or raise in strict mode).
    forbid_external=True refuses remote wsdl:/xsd: imports and local ones
    outside the document's directory (or bundle) — recommended for
    untrusted sources; relative imports within it still work. huge_tree=True lifts libxml2 depth/size limits
    for very large WSDLs; leave off for untrusted input.
    """
    given = sum(x is not None for x in (source, content, files))
    if given != 1:
        raise ConversionError(
            "pass exactly one of: source (path/URL/zip), content "
            "(document str/bytes), or files (bundle mapping)"
        )
    kwargs: dict[str, Any] = dict(
        service=service, port=port, prefer_soap12=prefer_soap12,
        strict=strict, forbid_external=forbid_external, huge_tree=huge_tree,
    )

    if content is not None:
        data = _as_bytes(content, "content")
        if data[:4] == b"PK\x03\x04":
            members = _zip_members(io.BytesIO(data))
            ent = _resolve_entry(members, entry)
            return _parse_bundle(members, ent, f"<memory>!{ent}", **kwargs)
        return _parse_bundle(
            {"document.wsdl": data}, "document.wsdl", "<memory>", **kwargs
        )

    if files is not None:
        if not isinstance(files, dict) or not files:
            raise ConversionError(
                "files must be a non-empty mapping of "
                "{relative-name: str|bytes}"
            )
        members = {
            str(name): _as_bytes(data, f"files[{name!r}]")
            for name, data in files.items()
        }
        ent = _resolve_entry(members, entry)
        return _parse_bundle(members, ent, f"<bundle:{ent}>", **kwargs)

    if not isinstance(source, (str, os.PathLike)):
        raise ConversionError(
            "source must be a WSDL file path or URL (str), "
            f"got {type(source).__name__}"
        )
    # A source that starts with '<' is document content, not a location —
    # catching it here beats the misleading not-a-file error zeep gives
    if isinstance(source, str) and source.lstrip().startswith("<"):
        raise ConversionError(
            "parse_wsdl expects a WSDL file path or URL as source, but "
            "received what looks like XML content — pass it via the "
            "content= parameter instead"
        )
    if os.path.isfile(source) and zipfile.is_zipfile(source):
        members = _zip_members(source)
        ent = _resolve_entry(members, entry)
        return _parse_bundle(members, ent, f"{source}!{ent}", **kwargs)
    if entry is not None:
        raise ConversionError(
            "entry= applies only to bundle input (zip/files); "
            "a plain source path or URL does not take one"
        )
    return _parse_wsdl_location(source, **kwargs)


def _parse_wsdl_location(
    source: str,
    *,
    service: str | None = None,
    port: str | None = None,
    prefer_soap12: bool = False,
    strict: bool = False,
    forbid_external: bool = False,
    huge_tree: bool = False,
) -> ParsedWsdl:
    # For local files, surface XML syntax errors with a line/column before
    # zeep either swallows them (lenient parse -> misleading "no operations")
    # or reports a cryptic internal error.
    if os.path.exists(source):
        with open(source, "rb") as f:
            _raw = f.read()
        _check = etree.XMLParser(resolve_entities=False, load_dtd=False,
                                 no_network=True, huge_tree=huge_tree)
        try:
            etree.fromstring(_raw, parser=_check)
        except etree.XMLSyntaxError as exc:
            raise ConversionError(f"invalid XML in '{source}': {exc}") from exc

    settings = Settings(
        strict=False, xml_huge_tree=huge_tree,
        forbid_dtd=True, forbid_entities=True,
        forbid_external=forbid_external,
    )
    transport = _ConfinedTransport(str(source)) if forbid_external else None
    try:
        install_anonymous_type_hook()
        client = Client(source, transport=transport, settings=settings)
    except (FileNotFoundError, ConversionError):
        raise
    except Exception as exc:  # malformed/unfetchable WSDL -> clean error
        label = str(source)
        if len(label) > 120:
            label = label[:120] + "…"
        raise ConversionError(
            f"could not parse WSDL '{label}': {exc}"
        ) from exc

    svc_doc, op_docs = _extract_wsdl_docs(source, huge_tree=huge_tree)
    xsd_meta = _collect_xsd_meta(client, source, transport=transport,
                                 huge_tree=huge_tree)

    operations: list[ParsedOperation] = []
    skipped: list[tuple[str, str]] = []
    seen: dict[str, Any] = {}  # op name -> input element qname
    used_ids: set[str] = set()
    first_service_name = None

    def sort_key(item):
        _, p = item
        is12 = isinstance(p.binding, Soap12Binding)
        return (not is12) if prefer_soap12 else is12

    for sname, svc in client.wsdl.services.items():
        if service and sname != service:
            continue
        if first_service_name is None:
            first_service_name = sname
        for pname, prt in sorted(svc.ports.items(), key=sort_key):
            if port and pname != port:
                continue
            binding = prt.binding
            if not isinstance(binding, SoapBinding):
                skipped.append((f"{sname}/{pname}", "non-SOAP binding"))
                continue
            soap_version = "1.2" if isinstance(binding, Soap12Binding) else "1.1"
            endpoint = prt.binding_options.get("address", "")
            for opname, op in binding._operations.items():
                style = getattr(op, "style", "document")
                body = getattr(op.input, "body", None) if op.input else None
                if body is None or not hasattr(getattr(body, "type", None), "elements"):
                    reason = (
                        f"style '{style}': input message has no resolvable body "
                        "element (rpc/encoded is not supported)"
                    )
                    if strict:
                        raise UnsupportedWsdlError(f"{opname}: {reason}")
                    skipped.append((opname, reason))
                    continue

                in_qname = getattr(body, "qname", None)
                if opname in seen:
                    if seen[opname] == in_qname:
                        continue  # same operation exposed via another port
                    op_id = f"{sname}_{opname}"
                else:
                    op_id = opname
                base_id = op_id
                n = 2
                while op_id in used_ids:
                    op_id = f"{base_id}_{n}"
                    n += 1

                out_body = None
                if op.output is not None:
                    out_body = getattr(op.output, "body", None)
                    if out_body is not None and not hasattr(
                        getattr(out_body, "type", None), "elements"
                    ):
                        out_body = None

                operations.append(
                    ParsedOperation(
                        name=opname,
                        op_id=op_id,
                        service=sname,
                        port=pname,
                        soap_action=op.soapaction or "",
                        soap_version=soap_version,
                        style=style,
                        endpoint=endpoint,
                        documentation=op_docs.get(opname),
                        input_element=body,
                        output_element=out_body,
                        headers=_extract_headers(op),
                        faults=_extract_faults(op),
                    )
                )
                seen[opname] = in_qname
                used_ids.add(op_id)

    if not operations and strict:
        raise UnsupportedWsdlError("no convertible SOAP operations found")

    for opname, reason in skipped:
        logger.warning("skipped %s: %s", opname, reason)

    return ParsedWsdl(
        source=source,
        name=first_service_name or "SoapService",
        documentation=svc_doc,
        operations=operations,
        xsd_meta=xsd_meta,
        skipped=skipped,
        schema=client.wsdl.types,
    )
