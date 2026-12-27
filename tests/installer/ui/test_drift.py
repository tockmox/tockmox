# SPDX-License-Identifier: Apache-2.0
"""The page looks like the console, and this fails when the two drift apart. Five rules, each also
run against a copy that breaks it, so a rule that can no longer fail is noticed."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
# What the five rules read. A broken copy is made from exactly these.
PARTS = ("install/ui/static", "install/ui/templates", "ui-kit", "tockmox-ui/app/static/brand")
# Words that may stand where a colour could, without naming one.
NO_COLOUR = ("transparent", "currentcolor", "inherit", "none", "0")
NAMED = ("white black red green blue yellow orange purple gray grey silver navy teal maroon olive lime aqua "
         "fuchsia pink brown gold crimson tomato coral salmon indigo violet ivory beige").split()


def read(root, path):
    with open(os.path.join(root, path), encoding="utf-8") as f:
        return f.read()


def vendored_copy(root):
    done = subprocess.run(
        [sys.executable, "-B", os.path.join(root, "ui-kit", "tools", "ui_kit.py"), "check",
         "--static", os.path.join(root, "install/ui/static/kit"),
         "--templates", os.path.join(root, "install/ui/templates/kit"),
         "--source", os.path.join(root, "ui-kit")], capture_output=True, text=True, check=False)
    return [] if done.returncode == 0 else [(done.stdout + done.stderr).strip() or "the kit copy differs"]


def own_colours_and_fonts(root):
    text = re.sub(r"/\*.*?\*/", "", read(root, "install/ui/static/page.css"), flags=re.S)
    found = []
    for prop, value in re.findall(r"([-a-z]+)\s*:\s*([^;{}]+)", text):
        bare = re.sub(r"var\(--[-a-zA-Z0-9]+\)", " ", value)
        if re.search(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla|hwb|lab|lch|oklab|oklch|color)\(", bare):
            found.append("%s: %s" % (prop, value))
        elif re.match(r"(color|background|border|outline|fill|stroke|box-shadow|--)", prop) and \
                any(w in NAMED for w in re.findall(r"[a-z]+", bare.lower()) if w not in NO_COLOUR):
            found.append("%s: %s" % (prop, value))
        elif prop == "font-family" and not re.fullmatch(r"\s*var\(--(tx-font-[-a-z]+|ui-font)\)\s*", value):
            found.append("%s: %s" % (prop, value))
        elif prop == "font" and value.strip() != "inherit":
            found.append("%s: %s" % (prop, value))
    return found


def unknown_classes(root):
    sheets = "".join(read(root, "install/ui/static/" + p)
                     for p in ("page.css", "kit/tockmox-tokens.css", "kit/kit-base.css", "kit/kit.css"))
    defined = set(re.findall(r"\.([a-zA-Z_][-a-zA-Z0-9_]*)", re.sub(r"url\([^)]*\)|/\*.*?\*/", "", sheets, flags=re.S)))
    used = set()
    for value in re.findall(r'class="([^"]*)"', read(root, "install/ui/static/index.html")):
        used.update(value.split())
    script = read(root, "install/ui/static/page.js")
    for value in re.findall(r'node\("[a-z]+", [^,()]+(?:\([^()]*\))?, "([^"]*)"', script):
        used.update(value.split())
    for value in re.findall(r'class="([^"]*)"', script):
        used.update(value.split())
    used.update(re.findall(r'"([-a-z ]+) st-" \+', script) and " ".join(re.findall(r'"([-a-z ]+) st-" \+', script)).split())
    words = re.search(r"var WORDS = \{(.*?)\};", script, re.S).group(1)
    used.update("st-" + k for k in re.findall(r'\["([a-z]+)",', words))
    used.update("st-" + k for k in re.findall(r'kind: "([a-z]+)"', script))
    used.update("st-" + k for k in re.findall(r'row\("([a-z]+)",', read(ROOT, "install/ui/detect.py")))
    used.update(re.findall(r'"(past)"', script))
    return sorted(c for c in used - defined - {"sv"} if not c.endswith("-"))   # "st-" + a name, joined in the script


def logos(root):
    ours, theirs = (os.path.join(root, p) for p in ("install/ui/static/brand", "tockmox-ui/app/static/brand"))
    found = []
    for name in sorted(os.listdir(ours)):
        with open(os.path.join(ours, name), "rb") as a:
            try:
                with open(os.path.join(theirs, name), "rb") as b:
                    if a.read() != b.read():
                        found.append(name)
            except FileNotFoundError:
                found.append(name)
    return found


def badges(root):
    """The status shapes in page.js are the kit's own, character for character."""
    macros = read(root, "ui-kit/templates/kit/macros.html")
    script = read(root, "install/ui/static/page.js")
    kit = dict((state, svg) for state, svg in re.findall(r'state == "(\w+)" -%}\n(<svg.*?</svg>)', macros, re.S))
    kit["unknown"] = re.search(r"{%- else -%}\n(<svg.*?</svg>)", macros, re.S).group(1)
    found = []
    for state in ("ok", "warning", "unknown"):
        mine = re.search(r"\b%s: '(<svg.*?</svg>)'" % state, script, re.S)
        if not mine or mine.group(1) != kit.get(state):
            found.append(state)
    return found


class Drift(unittest.TestCase):
    def broken(self, path, old, new):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for part in PARTS:
            shutil.copytree(os.path.join(ROOT, part), os.path.join(folder.name, part))
        with open(os.path.join(folder.name, path), "rb") as f:
            data = f.read()
        self.assertIn(old, data, path)
        with open(os.path.join(folder.name, path), "wb") as f:
            f.write(data.replace(old, new, 1))
        return folder.name

    def test_1_the_copy_of_the_kit(self):
        self.assertEqual(vendored_copy(ROOT), [])
        self.assertTrue(vendored_copy(self.broken("install/ui/static/kit/kit.css", b"{", b"{ ")))
        self.assertTrue(vendored_copy(self.broken("ui-kit/static/kit.css", b"{", b"{ ")))

    def test_2_no_colour_or_font_of_its_own(self):
        self.assertEqual(own_colours_and_fonts(ROOT), [])
        for bad in (b"color: #abc;", b"background: rgb(1, 2, 3);", b"border-left: 3px solid orange;",
                    b"font-family: Arial;"):
            root = self.broken("install/ui/static/page.css", b"main {", b"main { " + bad)
            self.assertTrue(own_colours_and_fonts(root), bad)

    def test_3_every_class_is_defined(self):
        self.assertEqual(unknown_classes(ROOT), [])
        for path, old, new in (("index.html", b'class="lede"', b'class="lede nowhere-1"'),
                               ("page.js", b'node("li"), div', b'node("li", "", "nowhere-3"), div'),
                               ("page.css", b".st-run", b".st-gone")):
            root = self.broken("install/ui/static/" + path, old, new)
            self.assertTrue(unknown_classes(root), new)

    def test_4_the_logo_files(self):
        self.assertEqual(logos(ROOT), [])
        self.assertTrue(logos(self.broken("install/ui/static/brand/tockmox-favicon.svg", b"<svg", b"<svg ")))

    def test_5_the_status_badges(self):
        self.assertEqual(badges(ROOT), [])
        self.assertTrue(badges(self.broken("install/ui/static/page.js", b'viewBox="', b'viewBox=" ')))


if __name__ == "__main__":
    unittest.main()
