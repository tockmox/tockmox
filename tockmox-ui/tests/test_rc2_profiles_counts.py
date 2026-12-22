# SPDX-License-Identifier: Apache-2.0
"""The Profiles page writes request counts with thousands separators, as the Budget page does."""
from tests.proto_support import _secret, world  # noqa: F401  (fixtures)
from tests.proto_support import lifecycle_full_doc, login_as, make_client, mac_series, write_report

DEMAND = 'sum by (model_group) (increase(litellm_deployment_success_responses_total[7d]))'


def test_profiles_demand_counts_have_thousands_separators(world, tmp_path):
    mac_series(world)
    world.series[DEMAND] = [({"model_group": "local-medium-next"}, 15230), ({"model_group": "ops-agent-30b"}, 37)]
    c, app, s = make_client(world, lifecycle_full_doc(report=write_report(tmp_path, [])))
    login_as(c, s, ["tockmox-admins"])
    t = c.get("/models/profiles").text
    assert "15,230 requests" in t and "15230 requests" not in t
    assert "37 requests" in t
