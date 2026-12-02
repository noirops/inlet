"""Raw-XML helpers for slide transitions and entrance animations.

python-pptx has no API for either, so we write the OOXML ourselves.
Every effect here was chosen because Keynote imports it as a matching build.
"""
from lxml import etree

NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
NS_P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
NS_P159 = "http://schemas.microsoft.com/office/powerpoint/2015/09/main"


def _frag(xml):
    return etree.fromstring(
        f'<root xmlns:p="{NS_P}" xmlns:mc="{NS_MC}" xmlns:p14="{NS_P14}" '
        f'xmlns:p159="{NS_P159}">{xml}</root>'
    )[0]


def _insert_after_clrmap(sld, el):
    """<p:transition> and <p:timing> must follow <p:clrMapOvr> in that order."""
    for tag in ("transition", "timing"):
        for old in sld.findall(f"{{{NS_P}}}{tag}"):
            sld.remove(old)
    for old in sld.findall(f"{{{NS_MC}}}AlternateContent"):
        sld.remove(old)
    anchor = sld.find(f"{{{NS_P}}}clrMapOvr")
    if anchor is None:
        anchor = sld.find(f"{{{NS_P}}}cSld")
    anchor.addnext(el)
    return el


def set_transition(slide, kind="morph", dur=1200):
    """kind: morph (falls back to fade where Morph is unsupported), fade, push, none."""
    sld = slide._element
    if kind == "morph":
        xml = (
            '<mc:AlternateContent>'
            f'<mc:Choice Requires="p159"><p:transition spd="slow" p14:dur="{dur}">'
            '<p159:morph option="byObject"/></p:transition></mc:Choice>'
            '<mc:Fallback><p:transition spd="slow"><p:fade/></p:transition></mc:Fallback>'
            '</mc:AlternateContent>'
        )
    elif kind == "fade":
        xml = f'<p:transition spd="med" p14:dur="{dur}"><p:fade/></p:transition>'
    elif kind == "push":
        xml = f'<p:transition spd="slow" p14:dur="{dur}"><p:push dir="u"/></p:transition>'
    else:
        return
    return _insert_after_clrmap(sld, _frag(xml))


class Builds:
    """Collects entrance animations for one slide, then writes <p:timing>.

    Each step is (shape, effect, delay_ms, dur_ms, trigger), where trigger is
    "after" (after previous), "with" (with previous) or "click".
    """

    def __init__(self, slide):
        self.slide = slide
        self.steps = []

    def add(self, shape, effect="fade", delay=0, dur=600, trigger="after", direction="b"):
        # Keynote turns "with previous + delay" into one-after-another builds, so a
        # staggered list of 16 items took ~5 s. Grouped items start together instead.
        if trigger == "with":
            delay = 0
        self.steps.append((shape.shape_id, effect, delay, dur, trigger, direction))
        return self

    def _effect_xml(self, ids, spid, effect, delay, dur, node, direction):
        cid = ids()
        vis = (
            f'<p:set><p:cBhvr><p:cTn id="{ids()}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>'
            f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl><p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
            '<p:to><p:strVal val="visible"/></p:to></p:set>'
        )
        if effect == "fade":
            preset, sub = 10, 0
            body = vis + (
                f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}"/>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:animEffect>'
            )
        elif effect == "wipe":
            # direction: l = reveals left-to-right, u = bottom-to-top
            filt = {"l": "wipe(left)", "u": "wipe(down)", "r": "wipe(right)", "d": "wipe(up)"}[direction]
            sub = {"l": 8, "u": 4, "r": 2, "d": 1}[direction]
            preset = 22
            body = vis + (
                f'<p:animEffect transition="in" filter="{filt}"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}"/>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:animEffect>'
            )
        elif effect == "rise":
            # PowerPoint "Float In" (up): fade plus a short travel from below.
            preset, sub = 42, 0
            body = vis + (
                f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}"/>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:animEffect>'
                f'<p:anim calcmode="lin" valueType="num"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}" decel="100000" fill="hold"/>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl><p:attrNameLst><p:attrName>ppt_x</p:attrName></p:attrNameLst></p:cBhvr>'
                '<p:tavLst><p:tav tm="0"><p:val><p:strVal val="#ppt_x"/></p:val></p:tav><p:tav tm="100000"><p:val><p:strVal val="#ppt_x"/></p:val></p:tav></p:tavLst></p:anim>'
                f'<p:anim calcmode="lin" valueType="num"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}" decel="100000" fill="hold"/>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl><p:attrNameLst><p:attrName>ppt_y</p:attrName></p:attrNameLst></p:cBhvr>'
                '<p:tavLst><p:tav tm="0"><p:val><p:strVal val="#ppt_y+.1"/></p:val></p:tav><p:tav tm="100000"><p:val><p:strVal val="#ppt_y"/></p:val></p:tav></p:tavLst></p:anim>'
            )
        elif effect == "zoom":
            # PowerPoint "Zoom" (basic, in): scales up from the centre with a fade.
            preset, sub = 53, 16
            body = vis + (
                f'<p:anim calcmode="lin" valueType="num"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}" fill="hold"/>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl><p:attrNameLst><p:attrName>ppt_w</p:attrName></p:attrNameLst></p:cBhvr>'
                '<p:tavLst><p:tav tm="0"><p:val><p:fltVal val="0"/></p:val></p:tav><p:tav tm="100000"><p:val><p:strVal val="#ppt_w"/></p:val></p:tav></p:tavLst></p:anim>'
                f'<p:anim calcmode="lin" valueType="num"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}" fill="hold"/>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl><p:attrNameLst><p:attrName>ppt_h</p:attrName></p:attrNameLst></p:cBhvr>'
                '<p:tavLst><p:tav tm="0"><p:val><p:fltVal val="0"/></p:val></p:tav><p:tav tm="100000"><p:val><p:strVal val="#ppt_h"/></p:val></p:tav></p:tavLst></p:anim>'
                f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}"/>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:animEffect>'
            )
        else:
            raise ValueError(effect)
        return (
            f'<p:par><p:cTn id="{cid}" presetID="{preset}" presetClass="entr" presetSubtype="{sub}" fill="hold" nodeType="{node}">'
            f'<p:stCondLst><p:cond delay="{delay}"/></p:stCondLst><p:childTnLst>{body}</p:childTnLst></p:cTn></p:par>'
        )

    def write(self):
        if not self.steps:
            return
        counter = iter(range(3, 10_000))
        ids = lambda: next(counter)

        # Group steps: a "click" or "after" step opens a new sequential group;
        # "with" steps join the current group at the same start time.
        groups = []  # list of (trigger, [steps])
        for st in self.steps:
            trig = st[4]
            if trig == "with" and groups:
                groups[-1][1][-1].append(st)
            elif trig == "after" and groups:
                groups[-1][1].append([st])
            else:
                groups.append((trig, [[st]]))

        click_pars = []
        for gi, (trig, seqs) in enumerate(groups):
            if trig == "click":
                start = '<p:cond delay="indefinite"/>'
            else:
                # first group starting automatically with the slide
                start = '<p:cond delay="indefinite"/><p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond>'
            outer_id = ids()
            inner = []
            t = 0
            for si, seq in enumerate(seqs):
                sub_id = ids()
                effs = []
                for k, (spid, eff, delay, dur, _trig, dirn) in enumerate(seq):
                    if si == 0 and k == 0:
                        node = "clickEffect" if trig == "click" else "afterEffect"
                    elif k == 0:
                        node = "afterEffect"
                    else:
                        node = "withEffect"
                    effs.append(self._effect_xml(ids, spid, eff, delay, dur, node, dirn))
                inner.append(
                    f'<p:par><p:cTn id="{sub_id}" fill="hold"><p:stCondLst><p:cond delay="{t}"/></p:stCondLst>'
                    f'<p:childTnLst>{"".join(effs)}</p:childTnLst></p:cTn></p:par>'
                )
                t += max(d + du for (_, _, d, du, _, _) in seq)
            click_pars.append(
                f'<p:par><p:cTn id="{outer_id}" fill="hold"><p:stCondLst>{start}</p:stCondLst>'
                f'<p:childTnLst>{"".join(inner)}</p:childTnLst></p:cTn></p:par>'
            )

        bld = "".join(f'<p:bldP spid="{s[0]}" grpId="0"/>' for s in self.steps if not _is_pic(self.slide, s[0]))
        xml = (
            '<p:timing><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
            '<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>'
            + "".join(click_pars)
            + '</p:childTnLst></p:cTn>'
            '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
            '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>'
            '</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst>'
            + (f'<p:bldLst>{bld}</p:bldLst>' if bld else "")
            + '</p:timing>'
        )
        sld = self.slide._element
        for old in sld.findall(f"{{{NS_P}}}timing"):
            sld.remove(old)
        # timing goes after the transition (or AlternateContent) if any
        last = None
        for el in sld:
            if el.tag in (f"{{{NS_P}}}clrMapOvr", f"{{{NS_P}}}transition", f"{{{NS_MC}}}AlternateContent"):
                last = el
        (last if last is not None else sld.find(f"{{{NS_P}}}cSld")).addnext(_frag(xml))


def _is_pic(slide, spid):
    for shp in slide.shapes:
        if shp.shape_id == spid:
            return shp.shape_type == 13  # pictures don't get bldP
    return False
