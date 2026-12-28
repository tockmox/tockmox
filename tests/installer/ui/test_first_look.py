# SPDX-License-Identifier: Apache-2.0
"""What a person reads first: whether the machine is big enough, and what to do when there is no cluster."""
import os
import unittest

import harness
import test_flow

import detect
import server


class Size(test_flow.Flow):
    """A machine below the documented size is named, and never called ready. It does not stop anybody."""

    def seen(self, cpu, memory, disk, nodes=1):
        self.cluster(nodes=[["node-%d" % n, "192.0.2.3%d" % n] for n in range(1, nodes + 1)],
                     capacity={"cpu": cpu, "memory": memory, "ephemeral-storage": disk})
        if not self.cookie:
            self.login()
        data = self.look()
        self.assertFalse(data["blocked"])
        return data, next(r for r in data["checks"] if "cores" in r["text"])

    def test_a_small_machine_is_a_warning_with_the_reason_and_a_link(self):
        data, row = self.seen("2", "8Gi", "40Gi")
        self.assertEqual((row["state"], data["small"]), ("warning", True))
        for words in ("2 cores", "8 GB", "40 GB", "8 cores", "24 GB", "250 GB", "may never start", "may not finish",
                      "fills up", "You can go on"):
            self.assertIn(words, row["text"])
        self.assertTrue(row["link"]["path"].startswith("docs/deployment/prerequisites.md#"))

    def test_only_what_is_short_is_explained(self):
        for given, there, not_there in ((("4", "24Gi", "250Gi"), "may never start", "fills up"),
                                        (("8", "16Gi", "250Gi"), "may not finish", "may never start"),
                                        (("8", "24Gi", "100Gi"), "fills up", "may not finish")):
            data, row = self.seen(*given)
            self.assertTrue(data["small"], given)
            self.assertIn(there, row["text"])
            self.assertNotIn(not_there, row["text"])

    def test_the_documented_size_passes_as_a_machine_reports_it(self):
        # 24 GB of memory reads as 23, and a 250 GB disk as 233 less what the system keeps for itself.
        data, row = self.seen("8", "23900000Ki", "215000000Ki")
        self.assertEqual((row["state"], data["small"]), ("ok", False))
        self.assertIn("23 GB", row["text"])

    def test_three_machines_are_measured_one_by_one(self):
        data, row = self.seen("4", "12Gi", "100Gi", nodes=3)   # together they would look like enough
        self.assertEqual((row["state"], data["small"]), ("warning", True))
        self.assertIn("node-1", row["text"])
        data, row = self.seen("8", "32Gi", "500Gi", nodes=3)
        self.assertEqual((row["state"], data["small"]), ("ok", False))


class Guide(unittest.TestCase):
    """What the page and the short pages say to each other."""

    def text(self, path):
        with open(os.path.join(harness.ROOT, path), encoding="utf-8") as f:
            return f.read()

    def anchors(self, path):
        text = self.text(path)
        slugs = [harness.re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-")
                 for h in harness.re.findall(r"^#+ (.+)$", text, harness.re.M)]
        return slugs + harness.re.findall(r'<a id="([^"]+)"', text)

    def test_every_link_into_the_guide_leads_to_something(self):
        page = self.text("install/ui/static/index.html")
        links = harness.re.findall(r'data-guide="([^"]+)"', page) + [detect.SIZE_LINK["path"]]
        self.assertIn("docs/deployment/one-machine.md", links)
        for link in links:
            path, _, anchor = link.partition("#")
            self.assertTrue(os.path.isfile(os.path.join(harness.ROOT, path)), link)
            if anchor:
                self.assertIn(anchor, self.anchors(path), link)

    def test_the_guide_is_the_one_of_this_release(self):
        base = "https://github.com/tockmox/tockmox/blob/"
        self.assertEqual(server.guide("0.9.1"), base + "release-0.9/")
        self.assertEqual(server.guide("0.9.1-rc2"), base + "release-0.9/")
        self.assertEqual(server.guide(""), base + "main/")
        real = server.version(os.path.join(harness.ROOT, "install"))
        self.assertEqual(server.guide(real), base + "release-" + ".".join(real.split(".")[:2]) + "/")

    def test_no_cluster_yet_names_the_short_page_and_its_file(self):
        page = self.text("install/ui/static/index.html")
        screen = page.split('data-view="nocluster"')[1].split("</section>")[0]
        self.assertIn(">Prepare one machine</a>", screen)
        self.assertIn('--kubeconfig "$HOME/.kube/tockmox" ui', screen)
        self.assertIn('"$HOME/.kube/tockmox"', self.text("docs/deployment/one-machine.md"))

    def test_both_pages_install_the_version_the_installer_pins(self):
        pinned = harness.re.search(r'^CHART_VERSION_DEFAULT="([0-9.]+)"', self.text("install/bootstrap-secrets.sh"),
                                   harness.re.M).group(1)
        page = self.text("docs/deployment/install-one-machine.md")
        block = page.split("helm install sealed-secrets")[1].split("```")[0]
        self.assertIn("--version " + pinned, block)
        long_page = self.text("docs/deployment/fresh-install.md")
        self.assertIn("export SEALED_SECRETS_CHART_VERSION=%s\n" % pinned, long_page)
        self.assertEqual(long_page.count("export SEALED_SECRETS_CHART_VERSION="), 1)


if __name__ == "__main__":
    unittest.main()
