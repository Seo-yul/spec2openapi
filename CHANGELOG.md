# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.8.1] - 2026-12-28

### Security
- `forbid_external=True` / `--forbid-external` also refuses local
  `wsdl:import`, `xsd:import` and `xsd:include` locations outside the
  WSDL's own directory (or bundle). It refused only http(s) imports, so an
  untrusted WSDL could name another XSD or WSDL file on the host by
  absolute path, `..`, `file:` URL or symlink and have its content appear
  in the generated spec.

### Changed
- With `forbid_external=True`, a WSDL that imports from a parent directory
  (`../schemas/a.xsd`) now raises `ConversionError`. Pass the files as a
  bundle (`files=` or a zip) instead, or leave the option off for a WSDL
  you trust.
- An XSD `fractionDigits` facet is kept as `x-fractionDigits` instead of a
  `multipleOf` of `10^-n`, which binary floating point cannot represent
  exactly — validators rejected valid values such as `0.07` (#159).

### Fixed
- The SOAP bridge unwraps the 3.1 nullable form `anyOf: [X, {type: null}]`,
  so a nillable complex element keeps its content and namespace on a spec
  converted with `--openapi-version 3.1` (#159).
- A simpleType declared without facets no longer borrows the facets or
  documentation of a same-named type in another namespace (#159).
- Enumerations on a restriction of a user simpleType take the base's XSD
  builtin type (`[1, 2]`, not `["1", "2"]` on an integer) (#159).
- Swagger upgrader: formData becomes `multipart/form-data` when `consumes`
  asks for it; Response Object `examples` keep their `null` values; a
  `$ref` to a global body parameter follows the operation's own `consumes`;
  `required: "false"` on body and formData parameters is false; a property
  named `default`/`enum`/`example`/`examples` is cleaned like any other
  schema; a non-mapping response and a non-string operationId raise
  `ConversionError` (a number is used as text) (#159).
- `validate`, `serve` and `agentize` read an http(s) URL without a file
  extension as OpenAPI/Swagger when it serves JSON or YAML, accept a zip
  bundle like `convert`, and `load_spec` reads flow-style YAML that starts
  with `{` (#159).
- Swagger upgrader: `x-` extensions on a Responses Object are kept as
  extensions, not converted as responses; a `null` property or definition
  is dropped (#159).
- `x-soap.refs` checks `$ref`s under names that look like data keywords —
  a property called `default` or `enum`, the `default` response (#159).
- `agentize` detects Japanese for kanji-heavy text whose kana letters are
  at least 5% of its kana and kanji; a stray `・` or `ー` does not count
  (#159).
- An element's or attribute's inline anonymous simpleType keeps its own
  facets and documentation, and no longer takes those of a named
  simpleType with the same name — zeep names an anonymous type after its
  element. Its facets follow the restriction chain (a base's facets, then
  its own); list types, including `NMTOKENS`/`IDREFS`/`ENTITIES`, drop
  length facets, which count items; an element's own documentation
  outranks its type's (#161).
- Enumerations of an `xsd:boolean` restriction are booleans, and
  enumeration values are unique after conversion (`true`/`1` is one
  value) (#161).
- Several `pattern` facets in one restriction are alternatives — a value
  matching any of them is valid; a derived type's pattern applies together
  with its base's (#161).
- A named simpleType follows its restriction chain like an inline one: it
  keeps its base's facets, and one restricting `NMTOKENS`, `IDREFS`,
  `ENTITIES` or a list type drops its length facets, which count items,
  not characters (#161).
- A nillable element with an enumeration accepts `null` (#161).
- An `INF`/`NaN` enumeration value or bound is not emitted; JSON has no
  form for it (#161).
- A simpleType whose base is not found in its own namespace takes no
  facets from a same-named type in the no-namespace scope (#161).
- The SOAP bridge writes floating-point values without an exponent
  (`0.00001`, not `1e-05`) — `xsd:decimal` has no exponent form — and
  non-finite values as `INF` / `-INF` / `NaN` (#159).
- Swagger upgrader: a `$ref` to a global response with a schema follows the
  operation's own `produces`; a Responses Object with only `x-` keys still
  gets a response code; non-mapping response `headers` raise
  `ConversionError` (#159).

## [0.8.0] - 2026-09-18

### Added
- `verify()` and `check_fastmcp_ready()` check `tool-name.length`: an
  operationId whose FastMCP 4 tool name would exceed 56 characters fails,
  because FastMCP truncates it (#155).

### Changed
- Converted operationIds are names FastMCP 4 exposes unchanged: at most 56
  characters (was 64), `_` runs collapsed, and the dedupe suffix kept
  inside the limit. Only ids FastMCP 4 would have exposed under a
  different name change; each change is recorded in `x-s2o.assumptions`
  as before (#155).
- `fastmcp.tool-materialized` checks that each operation's tool is exposed
  under the name FastMCP 4 derives from its operationId, instead of
  counting tools (#155).
- `agentize --rename-tools` applies only names FastMCP 4 exposes unchanged
  (`[A-Za-z0-9_]`, at most 56 characters, no double or edge underscores)
  (#155).

### Fixed
- `tool-name.normalization-collision` and `tool-name.normalized` follow
  FastMCP 4's naming — the part before `__`, slugified, truncated to 56 —
  so they report the collisions and renames it produces (#155).
- `tool-name.present` fails an operationId from which FastMCP 4 derives an
  empty tool name, such as `__internal` or `-` (#155).
- `agentize` keeps the `Errors: ...` / `Example ...:` lines that
  `minify_for_mcp` folded into an operation description when it writes a
  new description, and `--rename-tools` moves the `x-s2o.minify.folded`
  record to the new `operationId`. A later minify no longer loses or
  duplicates those lines (#153).
- `agentize` rejects an input that fails `verify()` in a way the run cannot
  fix before the first model call instead of after every call; `--dry-run`
  reports it. Fields the run fills (an empty `description:`, for instance)
  and, with `--rename-tools`, a missing or rule-breaking `operationId` on an
  operation it queries are left for it to fix (#153).
- `agentize` writes an example on an `array` / `object` property only when
  it parses as finite JSON of that shape, and none on a property whose type
  comes from `$ref` or an untyped `allOf` / `oneOf` / `anyOf` (#153).
- An operation without an `operationId` whose description holds only folded
  lines counts as undocumented, matching the `"METHOD /path"` key minify
  records it under (#153).
- `spec2openapi agentize` exits 2 with "모든 LLM 호출이 실패" only when none
  of the calls that produce suggestions answered; a run where some did
  writes its output (#153).

## [0.7.0] - 2026-09-18

### Added
- `spec2openapi agentize` — an optional command that uses an LLM to write
  the descriptions a source spec leaves empty: schema properties, operation
  summaries, and parameter docs. `--rename-tools` also replaces
  machine-generated `operationId`s with readable tool names, and
  `--self-check` re-reads the finished tool payload and reports operations
  that are still ambiguous.

  The generative path is separate from the deterministic one: it is its own
  subcommand, and `minify_for_mcp` and the converters are untouched. The
  model returns **strings only**, and where they may be written is a regex
  whitelist over JSON Pointers — `type`, `required`, `$ref`, `xml` and the
  `x-soap` runtime contract are unreachable by any response. Every
  suggestion carries a grounding grade (`named` / `documented` / `inferred`
  / `speculative`); ungrounded guesses are dropped unless
  `--allow-speculative` is given. Deterministic work runs first, so the
  model is only asked what the document does not already answer. After
  applying, `verify()` re-runs and **any failure aborts the run and writes
  nothing**. What was generated is recorded under root `x-s2o.agentize` as
  JSON Pointers, outside the schema nodes, so re-runs are idempotent and a
  reviewer can tell model-written prose from the rest.

  The output language is decided before the first call — detected from the
  prose already in the spec — and printed with the preflight line;
  `--language` overrides it.

  Requires an optional extra: `pip install 'spec2openapi[llm-anthropic]'`
  or `[llm-openai]`. `import spec2openapi` pulls in neither SDK, and the
  base install gains no dependencies. `--dry-run` makes no API call.
  Documented in both READMEs.

### Changed
- The `[mcp]` extra requires FastMCP 4 (`fastmcp>=4.0`) and uses `httpx2`
  instead of `httpx`. `SoapBridgeTransport` is an
  `httpx2.AsyncBaseTransport`, so a hand-built client mounts it on an
  `httpx2.AsyncClient`. TLS certificates are checked against the operating
  system's trust store; with `SPEC2OPENAPI_TRUST_ENV` on, `SSL_CERT_FILE` /
  `SSL_CERT_DIR` take precedence.
- `minify_for_mcp(drop_value_examples=True)` also removes parameter-level
  `example` values, which FastMCP copies into the tool's input schema.
- `x-soap-choice` entries describe *branches*, not individual elements
  (#141). A `members[]` entry is still a bare property name for the usual
  single-element branch, but a branch that is itself an `xsd:sequence` now
  appears as a list of names: those elements belong together and are
  chosen or omitted as a unit. Previously they were flattened into
  separate members, so the bridge rejected a payload the XSD requires.
  Documented in both READMEs; the SOAP bridge and the `x-soap.choice`
  verification check understand both shapes, and the bridge rejects a
  payload that fills a bundled branch only partway — those elements are
  chosen or omitted as a unit.

### Fixed
- `verify()`'s FastMCP round-trip and `agentize --self-check` read tool
  input schemas by the MCP SDK's `input_schema` field, so the reported
  parameters stay correct with FastMCP's camelCase compatibility layer
  turned off.
- Each converted spec gets its own SOAP fault schema (#142). Every 3.0
  document from `convert_wsdl` previously aliased one process-global
  dict, so editing `components.schemas.SoapFault` on one spec silently
  changed every later conversion in the same process.
- `spec_has_soap` and the runtime's REST detection now agree with the
  canonical operation walk (#142): the REST check skipped the `trace`
  method entirely, and `spec_has_soap` had no method filter, so a value
  under a path item that was not an operation could read as SOAP.
- Conversion no longer silently drops a `$ref` that has sibling keys
  including `allOf` (#141) — the sibling spread overwrote the wrapper, so
  the referenced schema vanished with no `x-s2o.lossy` record.
- Multi-type schemas (`type: ["array", "null"]`, `type: ["file"]`) are
  collapsed *before* the `type: file` and array-needs-`items` fixups run,
  so they no longer emit documents that fail validation (#141).
- `nullable` survives the OpenAPI 3.1 conversion on schemas where it
  cannot be folded into a `type` — `allOf`/`$ref`-wrapped, enum-only, or
  type-less schemas are now expressed as `anyOf: [schema, {type: null}]`
  instead of losing the null case (#141).
- A property literally named `nullable`, `enum`, or `exclusiveMinimum` is
  no longer mangled by the 3.1 conversion: keys inside `properties` maps
  are names, not keywords (#141).
- The `default` response subtree is no longer treated as opaque data by
  the null-stripping pass, which left invalid `null` values in the output
  and shared the subtree with the input document by reference (#141).
- The OpenAPI 3.1 conversion walks name-keyed maps (`responses`, `headers`,
  component maps) instead of copying any entry whose key happens to match a
  JSON Schema data keyword. A `default` response carrying a `nullable`
  schema previously reached the output unconverted, producing a 3.1
  document with a keyword JSON Schema 2020-12 does not define. Media-type
  `examples` stay opaque — an Example Object's `value` is data, not schema.
- XSD enumerations and numeric bounds are converted to the base type, so
  a restriction on `xs:int` no longer yields the unsatisfiable
  `{type: integer, enum: ["1", "2"]}`, and 64-bit bounds keep their
  precision instead of passing through `float` (#141).
- A document nested past 200 levels raises `ConversionError` instead of
  `RecursionError`, keeping the "every failure is a ConversionError"
  contract (#141).
- A doc/literal wrapper of simple type carries the `xml: {x-text: true}`
  annotation, so the bridge serializes its value as the wrapper's text
  rather than a `<value>` child element (#141).
- `nillable` is preserved on complex and `$ref` elements; a complexType
  containing only `xsd:any` is no longer misclassified as simpleContent;
  XSD `pattern` facets are anchored to match XSD semantics; and the
  metadata scrapers honor `--huge-tree` instead of dropping all facets and
  documentation on very large WSDLs (#141).
- Malformed `responses`/`securityDefinitions`/`info` sections raise
  `ConversionError` instead of a raw `AttributeError`/`ValueError`; a path
  key that collides after normalization is recorded rather than silently
  overwriting; response-header conversion applies the full schema fixups
  and records dropped `collectionFormat`; and an operation-level empty
  `consumes`/`produces` now clears the global instead of inheriting it
  (#141).
- The SOAP bridge no longer reports a failed call as a success (#140): an
  HTTP 4xx/5xx response whose body is a well-formed non-Fault envelope was
  answered as HTTP 200, telling the model an operation that never ran had
  succeeded. It now returns the real status with a fault payload, like the
  empty / non-XML / no-Body branches always did.
- Declared `soap:header` parts are serialized instead of silently dropped
  (#140). Values are injected at deployment level — `BridgeOptions(
  soap_headers=...)` or `SPEC2OPENAPI_SOAP_HEADERS` (a JSON object keyed by
  part or element name) — and a header the spec declares but the runtime
  cannot supply now logs a warning once per operation instead of producing
  an envelope the server rejects.
- Response values are coerced on OpenAPI 3.1 specs too (#140): `_coerce`
  compared `type` only to the 3.0 string form, so a spec converted with
  `--openapi-version 3.1` returned numbers and booleans to the model as
  JSON strings.
- `NaN`/`INF` values from the wire are left as strings rather than coerced
  to non-finite floats that serialize as invalid JSON (#140).
- `components:`, `components.schemas:`, and `paths:` present-but-null no
  longer crash the bridge's spec index with `AttributeError` (#140).
- A null `soapAction` no longer sends the literal `SOAPAction: "None"`, and
  an unquoted `soapVersion: 1.2` (which YAML reads as a float) no longer
  falls back to 1.1 framing (#140). Version normalization is now shared by
  envelope construction, request headers, and response parsing, so framing
  and namespace cannot disagree.

### Security
- Bundle member names are now validated after backslash normalization, and
  every write is confined to the extraction directory by an absolute-path
  containment check (#139). A member named `\tmp\x` previously passed the
  guard (not absolute on POSIX, no `..`) and then escaped the temp
  directory when the name was normalized for `os.path.join` — an arbitrary
  file write for callers converting untrusted bundles.
- The uncompressed-size cap is enforced *while* decompressing an archive
  instead of after (#139): declared member sizes are rejected up front and
  each member is read one byte past the remaining budget, so a zip bomb is
  refused without ever allocating the memory the cap is meant to bound.
- A set-but-empty `SPEC2OPENAPI_VERIFY` no longer disables TLS certificate
  verification (#139). Empty now means "leave the default" for every
  boolean env var, matching `SPEC2OPENAPI_TIMEOUT` and the string vars;
  previously the common `VERIFY=""` manifest idiom silently turned
  certificate validation off for every SOAP call.

## [0.6.0] - 2026-08-16

### Added
- `verify` — structured, library-level verification of a converted spec.
  Runs a registry of checks (document shape, MCP tool-name rules, the
  project's `x-soap` contract, and — when the optional dependencies are
  installed — openapi-spec-validator and a FastMCP in-memory round-trip)
  and returns a `VerifyReport`: deterministic, JSON-serializable
  (`to_dict()`), with per-check id, status (`pass`/`warn`/`fail`/`skip`),
  location, and normative citations (`refs`, e.g. SEP-986 for tool-name
  rules). Every check id appears in the report at least once, so "checked
  and passed" is always distinguishable from "could not check";
  `report.ok` ignores skips while `report.complete` exposes them.
  `verify` never raises. `check_fastmcp_ready` is unchanged (frozen check
  set and messages) and now delegates to the same engine.
- `spec2openapi validate --format json` prints the `verify()` report as
  JSON for CI pipelines.

### Changed
- `spec2openapi validate` now also fails (exit 1) on x-soap contract
  violations and non-3.x documents that previously passed; warn-level
  notes (missing descriptions, missing endpoint) print as `note:` lines.
  Use `--format json` to gate on specific check ids.

## [0.5.0] - 2026-08-08

### Added
- `minify_for_mcp` (#128): optional post-processing that shrinks and
  enriches the LLM-facing MCP tool payload of a converted spec. Foreign
  vendor `x-*` extensions are removed from schema subtrees — the
  locations FastMCP copies verbatim into tool schemas — while everything
  a runtime or reader needs survives (`x-soap*`, `xml` annotations
  including `x-text`, `x-s2o`, `x-fastmcp-*`, the lossy-preservation
  companions `x-pattern`/`x-collectionFormat`, and documentation-bearing
  extensions such as `x-enum-varnames`; `keep_extensions=` protects
  custom ones). `enrich=("errors", "examples")` folds error responses
  and media-type examples into tool descriptions and hoists
  parameter-level `example` values into the parameter schema, using only
  facts already present in the document. Opt-in trims: `max_description`
  and `drop_value_examples`. For any option combination the output stays
  a valid, FastMCP-ready OpenAPI document, serving behavior is unchanged
  (byte-identical SOAP envelopes), the function is deterministic and
  idempotent, and removals are summarized under `x-s2o.minify`.
  Swagger 2.0 input raises `ConversionError` (convert first).

## [0.4.0] - 2026-07-19

### Added
- `convert_wsdl`/`parse_wsdl` accept in-memory and multi-file input
  (#119): `content=` takes the document itself as str/bytes (zip bytes
  are detected and treated as a bundle), `files=` takes an in-memory
  bundle whose relative imports resolve within it (`entry` auto-detected
  for a single `.wsdl`), and a `source` path to a zip archive is
  unpacked — with zip-slip-safe member names, an uncompressed size cap,
  and a logical source label (`<memory>`, `<bundle:entry>`,
  `archive.zip!entry`) in `x-soap.wsdl` and error messages.
  `spec2openapi convert -` reads the WSDL from stdin. Exactly one input
  kind must be given; violations raise `ConversionError`.
- WSDL-converted schemas carry deterministic, source-derived `example`
  values (#117): the first enumeration value, or a fixed canonical
  formatting illustration for date/time/duration formats — no value
  synthesis, and a property with an XSD `default` keeps only the
  default. Helps LLMs produce correctly-formatted tool arguments.
- XSD substitution groups are supported (#115): a reference to a
  substitution-group head converts to a `oneOf` of self-describing
  single-property branches (`{"creditCard": {…}}` names the wire
  element), with member schemas as components, transitive membership,
  abstract heads/members excluded, and an `x-soap-substitution` marker
  the SOAP bridge uses to serialize the chosen member element (and to
  wrap the wire element back symmetrically on responses). Previously
  the head's base type was emitted and the members silently vanished.
  `blocking`/`final` constraints are ignored.

### Fixed
- WSDL parse failures now stay inside the `ConversionError` contract
  (#113): a malformed/unfetchable WSDL raises `ConversionError`
  (previously bare `ValueError`) with the source label truncated,
  `UnsupportedWsdlError` (strict-mode skips, no convertible operations)
  is a `ConversionError` subclass, and passing WSDL *content* instead of
  a path/URL is detected early with a targeted hint.

## [0.3.0] - 2026-07-19

### Added
- Common vendor extensions carrying recoverable native meaning are
  promoted to OpenAPI 3 keywords (#95): parameter-level `x-example`
  becomes `example` (Swagger 2.0 parameters had no native field), and
  schema-level `x-oneOf`/`x-anyOf` lists become `oneOf`/`anyOf` with all
  schema fixups applied to their members — skipped when the native
  keyword is already present, recorded in `x-s2o.assumptions`.
- `check_fastmcp_ready(spec) -> list[str]`: the static FastMCP-readiness
  checks behind `spec2openapi validate` (operations present, safe/unique
  operationIds — including collisions that would only appear after
  FastMCP's tool-name normalization — and SOAP wrapper elements) are now
  a public, dependency-free library function; the CLI consumes it so the
  two paths cannot drift (#87).
- The package now ships a `py.typed` marker (PEP 561), so mypy/pyright
  pick up the library's type hints in consumer projects (#85).
- Opt-in real-world corpus test suite (`python -m pytest -m corpus`): a
  stratified sample of public Swagger 2.0 definitions from APIs.guru is
  converted and checked against the 3.0/3.1 validators and a live FastMCP
  round-trip, with a tracked known-failures allowlist so only regressions
  fail (#71).
- `upgrade`/`validate`/`serve` (and `load_spec`) accept http(s) URLs for
  Swagger/OpenAPI sources, matching `convert`'s WSDL-URL support; fetch
  errors are reported with the URL (#69).
- `--strict` on `spec2openapi upgrade` (and `strict=True` on
  `convert_swagger`): fail with the full list of assumption/lossy records
  when the conversion would need any, for pipelines that must not accept
  guessed conversions (#63).

### Changed
- Identical `x-s2o` records are aggregated to `<message> (×N)` in
  first-occurrence order — one real-world document repeated the same
  assumption 171 times — applied to `assumptions`, `lossy`, and the
  `strict` failure listing (#99).
- Two previously-silent auto-fixes are now recorded (#63): dropping
  `allowEmptyValue` from a non-query parameter (`x-s2o.lossy`) and
  renaming a colliding operationId (`same` → `same_2`,
  `x-s2o.assumptions`).
- A missing response `description` is now filled with the standard HTTP
  status phrase (`200 → "OK"`, `404 → "Not Found"`, `default → "Default
  response"`; unknown codes stay empty) instead of always an empty
  string — better tool descriptions for LLMs; still recorded in
  `x-s2o.assumptions` (#61).
- Library-first documentation (#88): the package docstring now lists the
  full core API, `dump_spec`/`build_spec`/`is_swagger2` gained
  docstrings, and the README Library sections (en/ko) document
  `ConversionError` handling, programmatic `x-s2o` access, `strict`,
  `forbid_external`, `check_fastmcp_ready`, the public-API boundary
  (`__all__`, PEP 561), and input/output substructure sharing.
- `import spec2openapi` no longer loads the SOAP stack: zeep/lxml (and
  the httpx they pull in) now load on first SOAP use (`convert_wsdl`,
  `parse_wsdl`, `build_spec`), cutting a Swagger-only import from
  ~200 ms to ~15 ms; the public surface is unchanged (#86).
- `load_spec` no longer silently replaces invalid bytes when fetching a
  spec over http(s): a document that is not valid UTF-8 now fails with a
  labeled `ConversionError` instead of converting with corrupted text
  (#84).

### Fixed
- A local `$ref` whose target does not exist in the source (e.g.
  `#/definitions/Missing`) becomes `{}` with an `x-s2o.lossy` record
  instead of a dangling component reference, and a property literally
  named `default`/`enum`/`example`/`discriminator`/`collectionFormat` is
  now treated as a property (schema fixups applied, `$ref`s rewritten)
  instead of triggering the same-named keyword handling (#96).
- Library entry points no longer leak exceptions outside the
  `ConversionError` contract (#84): a non-Swagger-2.0 mapping and a
  document that parses to a non-mapping now raise `ConversionError`
  (previously bare `ValueError`), a non-UTF-8 local file raises a
  labeled `ConversionError` (previously a raw `UnicodeDecodeError`
  without the file name), and `spec_has_soap` returns `False` on
  malformed input instead of crashing.
- `convert_swagger`, `convert_wsdl`, and `build_spec` now validate the
  `openapi_version` argument: unsupported values (`"3.2"`, `"2.0"`) raise
  `ConversionError` naming the accepted forms instead of silently
  emitting a 3.0 document, and numeric `3.0`/`3.1` (with or without a
  patch suffix) are accepted instead of crashing; `convert_wsdl` rejects
  a bad version before fetching/parsing the WSDL (#83).
- Deep local `$ref`s that address an arbitrary document location
  (`#/paths/.../responses/200/schema/...`,
  `#/definitions/Foo/properties/bar`) no longer dangle after the
  conversion moves their target: each unique pointer is resolved once and
  its target hoisted to a synthesized `components.schemas` entry, with
  every use site becoming a normal `$ref` — keeping the output linear in
  the source size even when hoisted targets reference each other —
  recorded in `x-s2o.assumptions`; reference cycles become legal
  recursive schemas (a degenerate pure-alias cycle is broken to `{}`)
  and unresolvable pointers become `{}`, recorded in `x-s2o.lossy`
  (#75, #101).
- A schema `pattern` that is not a compilable regex (ECMA-only syntax
  such as `\p{...}` property escapes or malformed class ranges) is
  preserved as `x-pattern` and recorded in `x-s2o.lossy` instead of
  producing a document the validation toolchain rejects; compilable
  patterns are untouched (#98).
- Duplicate parameters no longer survive conversion (#97): a parameter
  `$ref` with no component home (a deep `#/paths/.../parameters/N`
  pointer or a dangling name) is resolved against the source and inlined
  (unresolvable → dropped, `x-s2o.lossy`), and the assembled parameter
  list is deduplicated by resolved (name, in) with the later definition
  winning (spec semantics: operation-level overrides path-item-level),
  recorded in `x-s2o.assumptions`.
- `collectionFormat` inside an Items Object (legal in Swagger 2.0 for
  nested-array serialization) no longer leaks into the OpenAPI 3 schema:
  it is preserved as `x-collectionFormat` and recorded in `x-s2o.lossy`,
  since OpenAPI 3 has no serialization keyword inside schemas (#76).
- A `default` that does not satisfy its own schema is now coerced when
  trivially convertible (`"1"` → `1` for integer/number, `"false"` →
  `false` for boolean, numeric/bool → string for string type; recorded
  in `x-s2o.assumptions`) and dropped otherwise — including a string
  default that violates the schema's own `pattern` (recorded in
  `x-s2o.lossy`) (#73).
- Percent-encoded `$ref` tokens (`#/definitions/Ref%20(of%20Bundle)`) are
  decoded (RFC 6901 + percent-encoding) before the sanitized-key lookup,
  so the rewritten reference points at the actual component instead of
  dangling (#74).
- Component keys are now sanitized across every namespace, not just
  schemas (#72): `securityDefinitions` / global `parameters` / global
  `responses` names with invalid characters (`Basic Auth`,
  `filter[code]`) map to valid `securitySchemes`/`parameters`/
  `requestBodies`/`responses` keys, with every reference rewritten —
  security requirement objects (root and operation) and `$ref`s.
  Renames recorded in `x-s2o.assumptions`.
- Siblings next to a schema `$ref` (commonly a `description`) are now
  wrapped in `allOf` so OpenAPI 3.0 consumers no longer silently ignore
  them; recorded in `x-s2o.assumptions` (#67).
- A templated `host`/`basePath` (`{region}.example.com`) now declares the
  template names under `servers[].variables` (empty defaults, recorded in
  `x-s2o.assumptions`) instead of emitting an unusable URL with undeclared
  variables (#65).
- A `$ref` to a global `formData` parameter is now dereferenced and merged
  into the operation's form `requestBody`, and the global entry (which has
  no standalone OpenAPI 3 equivalent) is dropped from components with an
  `x-s2o` record — previously the output carried an invalid
  `in: formData` component and an unresolved `$ref` (#59).
- A string-valued `consumes`/`produces` (a spec violation seen in the
  wild) is now wrapped into a list instead of being split into characters,
  which silently corrupted the `content` map keys; recorded in
  `x-s2o.assumptions` (#55).
- Five more non-conformant inputs are normalized instead of passing
  through as invalid OpenAPI 3 (#57): a draft-4 boolean `required` on a
  property is hoisted into the parent's `required` array; a literal
  `type: 'null'` becomes `nullable: true`; a tuple-style `items` array is
  collapsed to a single schema (or `anyOf`); a non-string `info.title`/
  `info.version` is coerced to a string; and `null` values on structural
  fields are stripped up front (`x-` extensions and `example`/`default`/
  `enum` data are preserved). All recorded in `x-s2o.assumptions`.

## [0.2.2] - 2026-07-17

### Fixed
- Library entry points reject the wrong input type with a clear error
  instead of crashing downstream (#50): `convert_swagger` requires a
  mapping and `convert_wsdl` a path/URL string — a mismatch raises
  `ConversionError` naming the expected and actual type; `is_swagger2`
  returns `False` for a non-mapping.
- Format errors are now traceable (#48): JSON/YAML syntax errors are
  prefixed with the source file path (in addition to the line/column the
  parser reports), and a malformed WSDL is pre-parsed so the error points
  at the XML syntax location (`invalid XML in <file>: … line X, column Y`)
  instead of a misleading "no convertible operations" or a cryptic
  zeep-internal message.

## [0.2.1] - 2026-07-14

### Added
- `ConversionError` (exported; subclass of `ValueError`) raised when a
  source cannot be faithfully converted, so failures surface as a clear
  message (CLI: `error: …`, exit 2) instead of a silent skip (#25).

### Changed
- Every converted parameter now carries an explicit boolean `required`
  (`false` when the Swagger source omitted it, `true` for path
  parameters), instead of relying on the OpenAPI default — same meaning,
  unambiguous output (#29).

### Fixed
- Swagger `definitions` names with invalid characters (spaces, slashes)
  are sanitized to valid OpenAPI 3 component keys, with every `$ref`
  rewritten to match and collisions deduped; renames recorded in
  `x-s2o.assumptions` (#33).
- More context-required OpenAPI 3 rules enforced (#31): a path key without
  a leading `/` is prefixed (Swagger paths and WSDL `--base-path`); a `tag`
  without a `name` is dropped; a `type: array` schema without `items` gets
  `items: {}` (parameters, form fields, and definitions). Recorded in
  `x-s2o`.
- Unconvertible input now fails loudly instead of being dropped silently
  (#25): an XSD element with an unresolvable type (which would drop a
  required schema property) and a WSDL that yields zero convertible SOAP
  operations both raise `ConversionError` with a message explaining what
  could not be converted.
- Recoverable Swagger defaults/skips that were previously applied silently
  are now recorded (#27): a synthesized `200` response for an operation
  with no `responses`, a missing response `description`, a dropped
  non-object path item or parameter — all recorded in `x-s2o`. An
  `xsd:any` now emits `additionalProperties: true` (with a warning)
  instead of being dropped.
- Swagger upgrader: `in: path` parameters are now forced to
  `required: true` (mandatory in OpenAPI 3); a source that omitted it no
  longer yields an invalid spec, and the coercion is recorded in
  `x-s2o.assumptions` (#15).
- Swagger upgrader no longer emits invalid `securitySchemes` (#17): an
  unknown security `type`, an `apiKey` missing `name`/`in`, or an `oauth2`
  flow missing its required URL(s) is dropped and recorded in
  `x-s2o.lossy` instead of producing a spec that fails validation.
- Swagger upgrader completes a partial `info` object (missing `title` or
  `version`, both required in OpenAPI 3) and injects a required path
  parameter for any `{template}` segment that lacks one, so the output no
  longer fails validation; both are recorded in `x-s2o.assumptions` (#19).
- Swagger upgrader respects parameter location (#21): `allowEmptyValue` is
  kept only on query parameters; `collectionFormat` maps to a location-legal
  `style` (path/header use `simple` instead of the invalid `form`); a
  `formData` parameter without a name is dropped (recorded in
  `x-s2o.lossy`) instead of crashing.
- Swagger upgrader hardened against non-conformant input (#23): a
  non-boolean `required` is coerced to a boolean; a non-path parameter
  without a `name` is dropped; a JSON-Schema `type` array is collapsed to
  a single type + `nullable` for 3.0 (re-expanded for 3.1); a
  `discriminator` object without `propertyName` is dropped. All recorded
  in `x-s2o`.

## [0.2.0] - 2026-07-13

### Changed
- Documentation repositioned to make the SOAP vs Swagger distinction
  explicit: Swagger 2.0 converts to a standard REST OpenAPI document that
  any runtime serves unchanged, while SOAP/WSDL converts to OpenAPI +
  `x-soap` and **requires the `[mcp]` bridge to be served** (#6).

### Fixed
- `spec2openapi serve` without the `[mcp]` extra now prints the install
  hint and exits with code 2 instead of crashing with a raw
  `ModuleNotFoundError` traceback (#4).
- **Core converter correctness** (#8):
  - operationIds are re-checked for uniqueness *after* normalization and
    64-char truncation, so two operations can no longer collide onto the
    same path and silently drop one (WSDL and Swagger paths).
  - a top-level `<xsd:choice>` is now detected (previously only nested
    choices produced `x-soap-choice`); choices whose branches are
    `<sequence>`s no longer mark every branch field `required`.
  - a WSDL type named `SoapFault` is no longer clobbered by the built-in
    fault schema.
  - attribute `xml.name` uses the real attribute name, not zeep's mangled
    `attr__id` key when an element and attribute share a name.
  - Swagger upgrader: operationId normalizing to empty falls back to a
    generated id; operation-level parameters override path-level ones
    instead of duplicating; `basePath` without a leading slash is
    normalized; boolean `exclusiveMinimum/Maximum` no longer leak into
    3.1 output; `example`/`default`/`enum` data values are no longer
    rewritten; paths-level vendor extensions and `$ref` path items are
    preserved; more silently-dropped constructs (second body param,
    formData `collectionFormat`, root `x-` extensions, missing `info`,
    oauth2 without `flow`) are now recorded in `x-s2o`.
- **Runtime (bridge/serve/CLI) robustness** (#10):
  - one-way SOAP operations with an empty 2xx body now succeed instead of
    failing with a spurious `InvalidXML` fault.
  - HTTP errors without a SOAP fault body report the real status code and
    body excerpt instead of a misleading `InvalidXML`/`NoBody` fault.
  - `x-soap-choice` is enforced when serializing: setting more than one
    member (or none of a required group) returns a client-side error
    instead of emitting invalid XML.
  - `SPEC2OPENAPI_TIMEOUT`/`VERIFY`/`TRUST_ENV` parsing no longer crashes
    on bad values (warns and falls back); boolean env vars are
    case-insensitive.
  - non-canonical XML booleans (e.g. `TRUE`) are no longer silently read
    as `False`.
  - CLI user-input errors (missing file, wrong type, malformed WSDL, bad
    output path) print a one-line `error:` and exit 2 instead of dumping a
    traceback.
  - WSDL files with a UTF-8 BOM and extension-less WSDL URLs are routed
    correctly; output `--format` inference is case-insensitive.
  - `validate` no longer flags path-level vendor extensions as operations,
    and validates REST specs that omit a `servers` entry.
  - `serve` warns when a spec mixes SOAP and REST operations (the
    reference runtime routes everything through the SOAP bridge).

## [0.1.0] - 2026-07-11

### Added
- **WSDL → OpenAPI 3.0/3.1 conversion** — document/literal and rpc/literal
  bindings, SOAP 1.1/1.2 (dual-port dedup, `--prefer-soap12`), nested complex
  types, arrays, attributes, `nillable`, inheritance (flattened
  `complexContent` extensions), `simpleContent` (value + attributes),
  `choice` (optional members + `x-soap-choice`), default values, recursive
  types, multi-service/multi-port WSDLs, operationId collision handling.
- **XSD facets and documentation carried into schemas** — enumerations,
  `pattern`, length and numeric bounds, `fractionDigits` (→ `multipleOf`),
  and `xsd:annotation`/`wsdl:documentation` → `description`, including from
  `xsd:import`-ed schemas.
- **`x-soap` vendor extensions** — SOAPAction, SOAP version, endpoint,
  wrapper element QNames, `soap:header` parts and declared faults, plus
  OpenAPI `xml` annotations carrying everything a call layer needs to
  serialize JSON ↔ literal XML.
- **Swagger 2.0 → OpenAPI 3.x upgrader** (`spec2openapi upgrade`,
  `convert_swagger()`) — full mechanical mapping (servers, requestBody,
  formData/multipart, `collectionFormat` → `style`/`explode`, `$ref`
  rewriting, security schemes, `type: file`, `x-nullable`, discriminator).
  Deterministic defaults for missing information recorded in
  `x-s2o.assumptions`; untranslatable constructs preserved as `x-`
  extensions and listed in `x-s2o.lossy`.
- **FastMCP compatibility guarantee** — operationIds generated in FastMCP's
  tool-name alphabet (`[A-Za-z0-9_]`, unique, ≤64 chars) so that
  *tool name == operationId*; `spec2openapi validate` verifies it with
  static checks, `openapi-spec-validator`, and a real
  `FastMCP.from_openapi()` round-trip.
- **CLI** — `convert` / `inspect` / `upgrade` / `validate` / `serve`
  (Swagger 2.0 input auto-detected and upgraded in memory).
- **Reference MCP runtime** (optional `[mcp]` extra) — SOAP bridge (custom
  httpx transport) converting MCP tool calls JSON ↔ SOAP envelopes, SOAP
  fault → MCP tool error mapping, Basic auth and WS-Security UsernameToken,
  fixed Dockerfile and Kubernetes ConfigMap/Deployment examples.

### Security
- All XML parsing (WSDL/XSD scraping, SOAP response parsing) disables DTD
  loading, entity resolution, and parser-level network access.
- `--forbid-external` (CLI) / `forbid_external=True` (API) refuses fetching
  remote `wsdl:`/`xsd:` imports — SSRF mitigation for WSDLs from untrusted
  sources; local relative imports keep working.
- libxml2 depth/size limits now apply by default; `--huge-tree` opts out
  for very large trusted WSDLs.
- CI workflow token restricted to read-only; the reference Docker image
  runs as a non-root user.

[Unreleased]: https://github.com/Seo-yul/spec2openapi/compare/v0.8.1...HEAD
[0.8.1]: https://github.com/Seo-yul/spec2openapi/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Seo-yul/spec2openapi/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/Seo-yul/spec2openapi/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/Seo-yul/spec2openapi/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Seo-yul/spec2openapi/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Seo-yul/spec2openapi/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Seo-yul/spec2openapi/compare/v0.2.2...v0.3.0
[0.2.2]: https://github.com/Seo-yul/spec2openapi/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/Seo-yul/spec2openapi/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/Seo-yul/spec2openapi/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Seo-yul/spec2openapi/releases/tag/v0.1.0
