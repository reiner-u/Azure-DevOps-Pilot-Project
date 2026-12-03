"""The Azure DevOps calls an upload needs, on top of defects.ado.AdoSession (sign-in, retries of nothing, errors).

Test Plans endpoints (testplan/...) need a token with Test Management; work item endpoints need Work Items. Each call
names which, so a refused call can say what the token is missing.
"""
import urllib.parse

from defects import ado

API = "7.1"
TEST_CASE = "Test Case"
CHUNK = 50                       # tags per WIQL query: an OR of CONTAINS clauses cannot be unbounded


class PermissionProblem(ado.AdoError):
    """The token works but may not do this; the message names the scope to add."""


def _scope_problem(error, scope):
    text = str(error)
    if "HTTP 401" in text or "HTTP 403" in text:
        return PermissionProblem(f"Azure DevOps refused the token for this ({text.split('.')[0]}). The token needs "
                                 f"{scope}. Make a new one with it and save it on the Connections tab.")
    return error


class TestPlans:
    def __init__(self, session):
        self.s = session
        self._fields = None

    def _get(self, tail, scope, **params):
        try:
            return self.s.request("GET", self.s._project_url(tail, **{"api-version": API, **params}))
        except ado.AdoError as e:
            raise _scope_problem(e, scope) from None

    # ----- who and what ---------------------------------------------------------------------------------------------
    def signed_in_as(self):
        answer = self.s.request("GET", self.s._url("/_apis/connectionData", **{"api-version": "7.1-preview"}))
        return (answer.get("authenticatedUser") or {}).get("providerDisplayName") or "(no name given)"

    def plans(self):
        """[(id, name)] of the project's test plans, by name."""
        answer = self._get("/_apis/testplan/plans", "Test Management (Read)")
        return sorted(((p["id"], p.get("name", "")) for p in answer.get("value", [])), key=lambda p: p[1].lower())

    def suites(self, plan_id):
        """[(id, name, depth, parent id)] of a plan's suites, as a tree read top-down (the root suite has depth 0)."""
        answer = self._get(f"/_apis/testplan/Plans/{plan_id}/suites", "Test Management (Read)")
        items = answer.get("value", [])
        children = {}
        for item in items:
            parent = (item.get("parentSuite") or {}).get("id")
            children.setdefault(parent, []).append(item)
        ordered = []

        def walk(parent, depth):
            for item in sorted(children.get(parent, []), key=lambda i: i.get("name", "").lower()):
                ordered.append((item["id"], item.get("name", ""), depth, parent))
                walk(item["id"], depth + 1)
        ids = {item["id"] for item in items}
        for root in [p for p in children if p is None or p not in ids]:
            walk(root, 0)
        return ordered

    def create_suite(self, plan_id, parent_id, name):
        try:
            answer = self.s.request("POST", self.s._project_url(f"/_apis/testplan/Plans/{plan_id}/suites",
                                                                **{"api-version": API}),
                                    {"suiteType": "staticTestSuite", "name": name, "parentSuite": {"id": parent_id}})
        except ado.AdoError as e:
            raise _scope_problem(e, "Test Management (Read & write)") from None
        return answer["id"]

    def field_names(self):
        """{display name: reference name} of every field on a Test Case in this project."""
        if self._fields is None:
            answer = self._get(f"/_apis/wit/workitemtypes/{urllib.parse.quote(TEST_CASE)}/fields", "Work Items (Read)")
            self._fields = {f.get("name"): f.get("referenceName") for f in answer.get("value", [])}
        return self._fields

    def field_type(self, reference):
        """"html", "string", "plainText"... of one field (the per-type list does not say)."""
        answer = self.s.request("GET", self.s._url(f"/_apis/wit/fields/{reference}", **{"api-version": API}))
        return answer.get("type") or ""

    # ----- writing ----------------------------------------------------------------------------------------------------
    def create_test_case(self, document):
        """Create one Test Case from a JSON Patch document; returns the new work item (id and fields)."""
        try:
            return self.s.request("POST", self.s._project_url("/_apis/wit/workitems/$Test%20Case",
                                                              **{"api-version": API}),
                                  document, content_type="application/json-patch+json")
        except ado.AdoError as e:
            raise _scope_problem(e, "Work Items (Read & write)") from None

    def update(self, work_item_id, document):
        return self.s.request("PATCH", self.s._project_url(f"/_apis/wit/workitems/{work_item_id}",
                                                           **{"api-version": API}),
                              document, content_type="application/json-patch+json")

    def add_to_suite(self, plan_id, suite_id, work_item_ids):
        try:
            self.s.request("POST", self.s._project_url(f"/_apis/testplan/Plans/{plan_id}/Suites/{suite_id}/TestCase",
                                                       **{"api-version": API}),
                           [{"workItem": {"id": int(i)}} for i in work_item_ids])
        except ado.AdoError as e:
            raise _scope_problem(e, "Test Management (Read & write)") from None

    # ----- reading back ------------------------------------------------------------------------------------------------
    def read_test_case(self, work_item_id):
        return self.s.request("GET", self.s._project_url(f"/_apis/wit/workitems/{work_item_id}",
                                                         **{"api-version": API, "$expand": "relations"}))

    def suite_test_case_ids(self, plan_id, suite_id):
        answer = self._get(f"/_apis/testplan/Plans/{plan_id}/Suites/{suite_id}/TestCase", "Test Management (Read)")
        return {int(item["workItem"]["id"]) for item in answer.get("value", [])}

    def existing_values(self, reference, values, chunk=200):
        """Which of these values a test case already holds in field `reference` -> {value: work item id}. A WIQL IN clause
        cannot be unbounded, so it asks in chunks."""
        values = [str(v) for v in values]
        found = {}
        for start in range(0, len(values), chunk):
            part = values[start:start + chunk]
            wanted = ", ".join(f"'{v}'" for v in part)
            query = (f"SELECT [System.Id] FROM workitems WHERE [System.WorkItemType] = '{TEST_CASE}' "
                     f"AND [System.TeamProject] = @project AND [{reference}] IN ({wanted})")
            answer = self.s.request("POST", self.s._project_url("/_apis/wit/wiql", **{"api-version": API}),
                                    {"query": query})
            ids = [str(item["id"]) for item in answer.get("workItems", [])]
            for start_ids in range(0, len(ids), 200):
                items = self.s.request("GET", self.s._url("/_apis/wit/workitems", ids=",".join(ids[start_ids:start_ids + 200]),
                                                          fields=f"System.Id,{reference}", **{"api-version": API}))
                for item in items.get("value", []):
                    value = item.get("fields", {}).get(reference)
                    if value is not None:
                        found.setdefault(str(value), item["id"])
        return found

    def existing_tags(self, tags):
        """Which of these tags are already on a test case in the project -> {tag: work item id}. Azure DevOps is the
        authority on what has been uploaded, not the local ledger (which can be missing, stale or on another machine)."""
        tags = list(tags)
        found = {}
        for start in range(0, len(tags), CHUNK):
            chunk = tags[start:start + CHUNK]
            clauses = " OR ".join(f"[System.Tags] CONTAINS '{t}'" for t in chunk)
            query = (f"SELECT [System.Id] FROM workitems WHERE [System.WorkItemType] = '{TEST_CASE}' "
                     f"AND [System.TeamProject] = @project AND ({clauses})")
            answer = self.s.request("POST", self.s._project_url("/_apis/wit/wiql", **{"api-version": API}),
                                    {"query": query})
            ids = [str(item["id"]) for item in answer.get("workItems", [])]
            for start_ids in range(0, len(ids), 200):
                batch = ids[start_ids:start_ids + 200]
                items = self.s.request("GET", self.s._url("/_apis/wit/workitems", ids=",".join(batch),
                                                          fields="System.Id,System.Tags", **{"api-version": API}))
                for item in items.get("value", []):
                    for tag in (item.get("fields", {}).get("System.Tags") or "").split(";"):
                        tag = tag.strip()
                        if tag in chunk:
                            found.setdefault(tag, item["id"])
        return found
