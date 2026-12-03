"""The Steps field of a test case, both ways.

Azure DevOps keeps a test case's steps in one field, Microsoft.VSTS.TCM.Steps, as XML:

    <steps id="0" last="3">
      <step id="2" type="ActionStep">       <- no expected result
        <parameterizedString isformatted="true">action (HTML)</parameterizedString>
        <parameterizedString isformatted="true">expected (HTML)</parameterizedString>
        <description/>
      </step>
      <step id="3" type="ValidateStep">     <- has an expected result
      ...
    </steps>

Step ids start at 2, the way the editor in Azure DevOps numbers them, and "last" is the highest id. The two strings are
HTML (isformatted="true"), so a line break has to be <br/> -- unlike the Excel import, the API does not turn a plain line
break into one -- and &, < and > are escaped for HTML first, then the whole string is escaped again for XML.

A picture belongs to a step through an attachment link whose comment reads "[TestStep=<step id>]:" (see step_id).
"""
import html
import re
import xml.etree.ElementTree as ElementTree
from xml.sax.saxutils import escape as xml_escape

FIRST_STEP_ID = 2
BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
TAG = re.compile(r"<[^>]+>")


def step_id(number):
    """The id Azure DevOps gives step `number` (1-based)."""
    return number + FIRST_STEP_ID - 1


def html_text(text):
    """Plain text as HTML for a step: escaped, lines joined by <br/>."""
    if not text:
        return ""
    return "<br/>".join(html.escape(line, quote=False) for line in str(text).replace("\r\n", "\n").split("\n"))


def plain_text(fragment):
    """HTML back to plain text: <br> variants become line breaks, other tags go, entities are undone."""
    if not fragment:
        return ""
    text = BREAK.sub("\n", fragment)
    text = re.sub(r"</(p|div)>\s*", "\n", text, flags=re.IGNORECASE)
    return html.unescape(TAG.sub("", text)).strip("\n")


def build(steps):
    """[(action, expected or None)] -> the Steps field."""
    parts = []
    for number, (action, expected) in enumerate(steps, 1):
        kind = "ValidateStep" if expected else "ActionStep"
        parts.append(f'<step id="{step_id(number)}" type="{kind}">'
                     f'<parameterizedString isformatted="true">{xml_escape(html_text(action))}</parameterizedString>'
                     f'<parameterizedString isformatted="true">{xml_escape(html_text(expected))}</parameterizedString>'
                     f'<description/></step>')
    return f'<steps id="0" last="{step_id(len(steps)) if steps else 0}">' + "".join(parts) + "</steps>"


def parse(xml):
    """The Steps field -> [(action, expected)] as plain text, for comparing what came back with what was sent."""
    if not xml:
        return []
    root = ElementTree.fromstring(xml)
    steps = []
    for step in root.iter("step"):
        strings = [s.text or "" for s in step.findall("parameterizedString")] + ["", ""]
        steps.append((plain_text(strings[0]), plain_text(strings[1])))
    return steps
