#!/usr/bin/env python3
"""Static lint for Apache JMeter .jmx test plans (no JMeter needed).

Checks structure, load-safety, secrets hygiene, parameterisation and
correlation. Called by validate-jmeter.sh; can be run directly:

    jmx_lint.py PLAN.jmx [--profile FILE.properties] [--strict] [--json]

Exit codes: 0 no errors, 1 errors found (or warnings with --strict), 2 unreadable input.
Standard library only.
"""
import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

THREAD_GROUPS = {
    "ThreadGroup", "SetupThreadGroup", "PostThreadGroup",
    "org.apache.jmeter.threads.openmodel.OpenModelThreadGroup",
}
SAMPLER_HINTS = ("Sampler", "SamplerProxy")
NON_NETWORK_SAMPLERS = {"TestAction", "DebugSampler"}
TIMER_HINT = "Timer"
ASSERTION_HINT = "Assertion"
HEAVY_GUI_LISTENERS = {
    "ViewResultsFullVisualizer": "View Results Tree",
    "TableVisualizer": "View Results in Table",
    "StatVisualizer": "Aggregate Report",
    "SummaryReport": "Summary Report",
    "GraphVisualizer": "Graph Results",
    "StatGraphVisualizer": "Aggregate Graph",
    "RespTimeGraphVisualizer": "Response Time Graph",
    "AssertionVisualizer": "Assertion Results",
    "ComparisonVisualizer": "Comparison Assertion Visualizer",
    "SimpleDataWriter": "Simple Data Writer",
}
PLUGIN_PREFIXES = ("kg.apc.", "com.blazemeter.", "com.googlecode.", "net.xmeter.", "com.di.jmeter.")
SECRET_NAME = re.compile(r"(pass(word|wd)?|secret|token|api[-_]?key|authorization|client[-_]?secret)", re.I)
PROP_REF = re.compile(r"\$\{__(?:P|property)\(\s*([A-Za-z0-9_.\-]+)\s*(,([^)]*))?\)\}")
VAR_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_.\-]*)\}")
BUILTIN_VARS = {"JMeterThread.last_sample_ok", "__jm__", "START.MS", "START.YMD", "START.HMS", "TESTSTART.MS"}


class Lint:
    def __init__(self):
        self.errors, self.warnings, self.info = [], [], []

    def error(self, msg): self.errors.append(msg)
    def warn(self, msg): self.warnings.append(msg)
    def note(self, msg): self.info.append(msg)


def read_properties(path):
    props = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s or s[0] in "#!" or "=" not in s:
                continue
            k, v = s.split("=", 1)
            props[k.strip()] = v.strip()
    return props


def enabled(el):
    return el.get("enabled", "true").lower() != "false"


def name_of(el):
    return f"{el.tag} '{el.get('testname', '')}'"


def prop(el, prop_name):
    """Text of a direct child property element with the given name attribute."""
    for child in el:
        if child.get("name") == prop_name:
            return (child.text or "").strip()
    return None


def all_text(el):
    """Every text and attribute value inside an element (not its hashTree subtree)."""
    out = []
    for node in el.iter():
        if node.text and node.text.strip():
            out.append(node.text)
    return out


def walk(tree_el, ancestors, visit, lint):
    """Walk a <hashTree>: children alternate element, hashTree."""
    kids = list(tree_el)
    i = 0
    while i < len(kids):
        el = kids[i]
        if el.tag == "hashTree":
            lint.error(f"malformed tree: unexpected <hashTree> without a preceding element under "
                       f"{name_of(ancestors[-1]) if ancestors else 'root'}")
            i += 1
            continue
        sub = kids[i + 1] if i + 1 < len(kids) and kids[i + 1].tag == "hashTree" else None
        if sub is None:
            lint.error(f"malformed tree: {name_of(el)} is not followed by its <hashTree/>")
            i += 1
        else:
            i += 2
        if not enabled(el):
            lint.note(f"disabled element skipped: {name_of(el)}")
            continue
        visit(el, sub, ancestors)
        if sub is not None:
            walk(sub, ancestors + [(el, sub)], visit, lint)


def lint_plan(path, profile_path=None):
    lint = Lint()
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        lint.error(f"not well-formed XML: {exc}")
        return lint, {}
    if root.tag != "jmeterTestPlan":
        lint.error(f"root element is <{root.tag}>, expected <jmeterTestPlan>")
        return lint, {}
    top = root.find("hashTree")
    if top is None:
        lint.error("missing top-level <hashTree>")
        return lint, {}

    profile = read_properties(profile_path) if profile_path else None
    state = {
        "testplans": 0, "thread_groups": [], "samplers": [], "timers": 0, "defined_vars": set(),
        "used_vars": {}, "props": {}, "csv": [], "http_defaults": [], "plugins": set(),
        "assert_scopes": [], "sampler_scopes": [], "timer_scopes": [],
    }

    def is_sampler(tag):
        return tag.endswith(SAMPLER_HINTS) or tag in NON_NETWORK_SAMPLERS

    def visit(el, sub, ancestors):
        tag = el.tag
        label = name_of(el)
        scope = tuple(id(a[0]) for a in ancestors)
        for attr in ("testclass", "guiclass"):
            val = el.get(attr, "")
            if val.startswith(PLUGIN_PREFIXES):
                state["plugins"].add(val)
        if tag.startswith(PLUGIN_PREFIXES):
            state["plugins"].add(tag)

        texts = all_text(el)
        for t in texts:
            for m in PROP_REF.finditer(t):
                has_default = m.group(2) is not None
                rec = state["props"].setdefault(m.group(1), {"default": False, "where": label})
                rec["default"] = rec["default"] or has_default
            stripped = PROP_REF.sub("", t)
            for m in VAR_REF.finditer(stripped):
                state["used_vars"].setdefault(m.group(1), label)

        if tag == "TestPlan":
            state["testplans"] += 1
            if prop(el, "TestPlan.functional_mode") == "true":
                lint.error("Test Plan has Functional Test Mode enabled - it saves full response data and must be off for load tests")
        elif tag in THREAD_GROUPS or tag.endswith("ThreadGroup"):
            state["thread_groups"].append(el)
            for pname, what in (("ThreadGroup.num_threads", "thread count"), ("ThreadGroup.ramp_time", "ramp-up")):
                v = prop(el, pname)
                if v is not None and "${" not in v and tag == "ThreadGroup":
                    lint.warn(f"{label}: {what} is hardcoded ({v}); use ${{__P(...)}} so the workload is configurable")
            loops = None
            for child in el:
                if child.get("name") == "ThreadGroup.main_controller":
                    loops = prop(child, "LoopController.loops")
            sched = prop(el, "ThreadGroup.scheduler")
            if tag == "ThreadGroup" and loops == "-1" and sched != "true":
                lint.error(f"{label}: loops forever with no scheduler/duration - the test would never end")
        elif tag == "Arguments":
            for arg in el.iter("elementProp"):
                if arg.get("elementType") == "Argument":
                    state["defined_vars"].add(arg.get("name", ""))
                    val = prop(arg, "Argument.value") or ""
                    if SECRET_NAME.search(arg.get("name", "")) and val and "${" not in val:
                        lint.error(f"{label}: variable '{arg.get('name')}' looks like a hardcoded secret")
        elif tag == "CSVDataSet":
            names = prop(el, "variableNames") or ""
            for n in re.split(r"[,;\t|]", names):
                if n.strip():
                    state["defined_vars"].add(n.strip())
            if not names:
                lint.note(f"{label}: variable names come from the CSV header line (cannot verify references statically)")
                state["csv_header_vars"] = True
            state["csv"].append((label, prop(el, "filename") or ""))
        elif tag in ("JSONPostProcessor", "RegexExtractor", "XPathExtractor", "XPath2Extractor",
                     "BoundaryExtractor", "HtmlExtractor", "JMESPathExtractor"):
            ref = (prop(el, "JSONPostProcessor.referenceNames") or prop(el, "RegexExtractor.refname")
                   or prop(el, "XPathExtractor.refname") or prop(el, "XPathExtractor2.refname")
                   or prop(el, "BoundaryExtractor.refname") or prop(el, "HtmlExtractor.refname")
                   or prop(el, "JMESExtractor.referenceName") or "")
            for n in ref.split(";"):
                if n.strip():
                    state["defined_vars"].add(n.strip())
            default = (prop(el, "JSONPostProcessor.defaultValues") or prop(el, "RegexExtractor.default")
                       or prop(el, "BoundaryExtractor.default") or "")
            if tag in ("JSONPostProcessor", "RegexExtractor", "BoundaryExtractor") and not default:
                lint.warn(f"{label}: no default value - a failed extraction leaves the previous value (or the literal "
                          f"${{{ref}}}) in later requests and hides correlation failures; set e.g. NOT_FOUND and assert on it")
        elif tag in ("JSR223PreProcessor", "JSR223PostProcessor", "JSR223Sampler", "BeanShellPreProcessor",
                     "BeanShellPostProcessor", "BeanShellSampler", "JSR223Assertion", "JSR223Timer", "JSR223Listener"):
            script = prop(el, "script") or ""
            for m in re.finditer(r"vars\.put(?:Object)?\(\s*[\"']([^\"']+)[\"']", script):
                state["defined_vars"].add(m.group(1))
            if tag.startswith("BeanShell"):
                lint.warn(f"{label}: BeanShell is slow under load; use a JSR223 element with Groovy")
            if "${" in script:
                lint.warn(f"{label}: script embeds ${{...}} directly, which defeats Groovy compilation caching; use vars.get()/props.get()")
        elif tag == "HeaderManager":
            for h in el.iter("elementProp"):
                hname = prop(h, "Header.name") or ""
                hval = prop(h, "Header.value") or ""
                if SECRET_NAME.search(hname) or hname.lower() in ("cookie", "x-api-key"):
                    literal = re.sub(r"^(Bearer|Basic|Token)\s+", "", hval, flags=re.I)
                    if literal and "${" not in literal:
                        lint.error(f"{label}: header '{hname}' has a hardcoded credential; inject it via a property/variable")
        elif tag == "AuthManager":
            for a in el.iter("elementProp"):
                pw = prop(a, "Authorization.password") or ""
                if pw and "${" not in pw:
                    lint.error(f"{label}: HTTP Authorization Manager contains a hardcoded password")
        elif tag == "ConfigTestElement" and el.get("guiclass") == "HttpDefaultsGui":
            state["http_defaults"].append(el)
        elif tag == "ResultCollector":
            gui = el.get("guiclass", "")
            fname = prop(el, "filename") or ""
            if gui in HEAVY_GUI_LISTENERS:
                lint.error(f"{label}: enabled GUI listener ({HEAVY_GUI_LISTENERS[gui]}) - remove or disable it; "
                           f"collect results with 'jmeter -n ... -l results.jtl' instead")
            elif fname:
                lint.warn(f"{label}: listener writes to '{fname}'; prefer the single -l results file")
        elif tag == "BackendListener":
            lint.note(f"{label}: Backend Listener present - confirm the monitoring backend is reachable before the run")
        elif tag == "DebugSampler" or tag == "DebugPostProcessor":
            lint.warn(f"{label}: debug element enabled - disable it for load runs")

        if TIMER_HINT in tag and not tag.endswith("Sampler"):
            state["timers"] += 1
        if ASSERTION_HINT in tag:
            # an assertion covers its parent sampler, or every sampler below its parent controller
            state["assert_scopes"].append(id(ancestors[-1][0]) if ancestors else None)
        if is_sampler(tag):
            state["samplers"].append(el)
            if tag not in NON_NETWORK_SAMPLERS:
                state["sampler_scopes"].append((el, (None,) + scope + (id(el),)))
            if tag == "HTTPSamplerProxy":
                domain = prop(el, "HTTPSampler.domain") or ""
                path_v = prop(el, "HTTPSampler.path") or ""
                if domain and "${" not in domain:
                    lint.warn(f"{label}: hardcoded host '{domain}'; leave it empty and set the host in HTTP Request Defaults via ${{__P(HOST)}}")
                if re.match(r"https?://", path_v) and "${" not in path_v.split("/")[2]:
                    lint.warn(f"{label}: full URL hardcoded in path; use HTTP Request Defaults + a relative path")
                if not prop(el, "HTTPSampler.method"):
                    lint.warn(f"{label}: no HTTP method set")
                for arg in el.iter("elementProp"):
                    aname = arg.get("name", "")
                    aval = prop(arg, "Argument.value") or ""
                    if arg.get("elementType") == "HTTPArgument" and SECRET_NAME.search(aname) and aval and "${" not in aval:
                        lint.error(f"{label}: parameter '{aname}' has a hardcoded secret value")
                body = " ".join(prop(a, "Argument.value") or "" for a in el.iter("elementProp")
                                if a.get("elementType") == "HTTPArgument")
                m = re.search(r"\"(password|secret|token|api_?key|client_secret)\"\s*:\s*\"([^\"$]+)\"", body, re.I)
                if m:
                    lint.error(f"{label}: request body contains a hardcoded '{m.group(1)}' value")

    walk(top, [], visit, lint)

    # ---- plan-level checks
    if state["testplans"] != 1:
        lint.error(f"expected exactly one enabled TestPlan element, found {state['testplans']}")
    if not state["thread_groups"]:
        lint.error("no enabled Thread Group - the plan would execute nothing")
    net_samplers = [s for s in state["samplers"] if s.tag not in NON_NETWORK_SAMPLERS]
    if not net_samplers:
        lint.error("no enabled samplers")

    # assertion coverage: a sampler is covered when an assertion sits in its own scope or any enclosing scope
    assert_scopes = set(state["assert_scopes"])
    for el, scope in state["sampler_scopes"]:
        if not any(node in assert_scopes for node in scope):
            lint.warn(f"{name_of(el)}: no assertion in scope - JMeter only fails on HTTP >= 400, so wrong 200 responses would count as success")

    if net_samplers and state["timers"] == 0:
        lint.warn("no timers at all: every thread fires requests as fast as it can (no think time, no rate cap). "
                  "Add think time and/or a Constant Throughput Timer")

    http = [s for s in net_samplers if s.tag == "HTTPSamplerProxy"]
    if http:
        if not state["http_defaults"]:
            lint.warn("no HTTP Request Defaults: host/port/timeouts are repeated per sampler")
        has_ct = any((prop(d, "HTTPSampler.connect_timeout") or "") for d in state["http_defaults"]) or \
            all((prop(s, "HTTPSampler.connect_timeout") or "") for s in http)
        has_rt = any((prop(d, "HTTPSampler.response_timeout") or "") for d in state["http_defaults"]) or \
            all((prop(s, "HTTPSampler.response_timeout") or "") for s in http)
        if not has_ct or not has_rt:
            lint.error("HTTP connect/response timeouts are not set: a hung server would block threads forever. "
                       "Set both in HTTP Request Defaults (CONNECT_TIMEOUT / RESPONSE_TIMEOUT)")

    if state["plugins"]:
        lint.warn("plan depends on third-party plugins (must be installed on every load generator): "
                  + ", ".join(sorted(state["plugins"])))

    # ---- properties
    for pname, rec in sorted(state["props"].items()):
        if profile is not None:
            if pname not in profile and not rec["default"]:
                derived = {"PROTOCOL", "HOST", "PORT", "BASE_PATH"}
                secrets = {s.strip() for s in profile.get("SECRET_ENV_VARS", "").split(",") if s.strip()}
                if pname in derived and "BASE_URL" in profile:
                    continue
                if pname in secrets:
                    continue
                lint.error(f"property '{pname}' has no default in the plan and is not defined in the profile (used in {rec['where']})")
        elif not rec["default"]:
            lint.note(f"property '{pname}' has no default; it must be supplied at run time")

    # ---- variables
    if not state.get("csv_header_vars"):
        for var, where in sorted(state["used_vars"].items()):
            base = var.split("_g")[0] if re.search(r"_g\d+$", var) else var
            base = re.sub(r"_(\d+|matchNr|ALL)$", "", base)
            if var in state["defined_vars"] or base in state["defined_vars"] or var in BUILTIN_VARS or var.startswith("__"):
                continue
            lint.warn(f"variable ${{{var}}} is used ({where}) but never defined by a CSV, extractor, UDV or script in this plan")

    # ---- data files
    plan_dir = os.path.dirname(os.path.abspath(path))
    for label, fname in state["csv"]:
        resolved = fname
        m = PROP_REF.fullmatch(fname)
        if m:
            pname, default = m.group(1), (m.group(3) or "").strip()
            resolved = (profile or {}).get(pname, default)
            if not resolved:
                lint.note(f"{label}: file name comes from property '{pname}' (not resolvable without a profile)")
                continue
        elif "${" in fname:
            lint.note(f"{label}: file name is dynamic ({fname}); not checked")
            continue
        if not resolved:
            lint.error(f"{label}: no file name")
            continue
        candidates = [resolved, os.path.join(plan_dir, resolved)]
        if profile_path:
            candidates.append(os.path.join(os.path.dirname(os.path.abspath(profile_path)), resolved))
        if not any(os.path.isfile(c) for c in candidates):
            lint.error(f"{label}: data file not found: {resolved}")

    summary = {
        "thread_groups": len(state["thread_groups"]),
        "samplers": len(net_samplers),
        "timers": state["timers"],
        "properties": sorted(state["props"]),
        "variables_defined": sorted(v for v in state["defined_vars"] if v),
        "plugins": sorted(state["plugins"]),
    }
    return lint, summary


def main():
    ap = argparse.ArgumentParser(description="Static lint for JMeter .jmx plans")
    ap.add_argument("plan")
    ap.add_argument("--profile", help="workload .properties file to resolve property references against")
    ap.add_argument("--strict", action="store_true", help="treat warnings as errors")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    a = ap.parse_args()
    for f in (a.plan, a.profile):
        if f and not os.path.isfile(f):
            print(f"ERROR: file not found: {f}", file=sys.stderr)
            return 2
    lint, summary = lint_plan(a.plan, a.profile)
    if a.json:
        print(json.dumps({"errors": lint.errors, "warnings": lint.warnings, "info": lint.info, "summary": summary}, indent=2))
    else:
        if summary:
            print(f"Plan: {a.plan}")
            print(f"  thread groups: {summary['thread_groups']}  samplers: {summary['samplers']}  timers: {summary['timers']}")
            print(f"  properties   : {', '.join(summary['properties']) or '-'}")
            print(f"  variables    : {', '.join(summary['variables_defined']) or '-'}")
        for m in lint.errors:
            print(f"ERROR: {m}")
        for m in lint.warnings:
            print(f"WARN:  {m}")
        for m in lint.info:
            print(f"INFO:  {m}")
        print(f"Result: {len(lint.errors)} error(s), {len(lint.warnings)} warning(s)")
    if lint.errors or (a.strict and lint.warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
