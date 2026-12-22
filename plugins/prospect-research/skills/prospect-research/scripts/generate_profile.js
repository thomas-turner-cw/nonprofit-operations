#!/usr/bin/env node
/**
 * generate_profile.js - turn a checked profile JSON file into a Word document.
 *
 *   node generate_profile.js profile.json [output.docx]
 *
 * The profile is checked first with check_profile.py, and nothing is written if
 * the check fails. Needs the "docx" package (npm install, in this folder).
 */
const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");

const SECTIONS = [
  ["biography", "Biography"],
  ["career_and_leadership", "Career and leadership roles"],
  ["capacity", "Capacity"],
  ["philanthropy", "Philanthropy"],
  ["cause_connections", "Connections to our cause"],
  ["education", "Education"],
  ["family", "Family"],
  ["interests", "Interests"],
  ["recognition", "Recognition"],
  ["media", "Media"],
  ["relationship_paths", "Paths to an introduction"],
];
const LIST_SECTIONS = new Set(["career_and_leadership", "recognition", "media", "relationship_paths"]);
const MARK = { confirmed: "", reported: " (reported)", estimated: " (estimate)" };

function main() {
  const [input, outArg] = process.argv.slice(2);
  if (!input) {
    console.error("usage: node generate_profile.js profile.json [output.docx]");
    process.exit(2);
  }
  const checker = path.join(__dirname, "check_profile.py");
  const checked = spawnSync("python3", [checker, input], { encoding: "utf-8" });
  process.stdout.write(checked.stdout || "");
  if (checked.status !== 0) {
    process.stderr.write(checked.stderr || "");
    console.error("No document written: the profile did not pass the check.");
    process.exit(1);
  }
  let docx;
  try {
    docx = require("docx");
  } catch (e) {
    console.error('The "docx" package is not installed. Run: npm install   (in ' + __dirname + ")");
    process.exit(2);
  }
  const profile = JSON.parse(fs.readFileSync(input, "utf-8"));
  const output = outArg || input.replace(/\.json$/i, "") + ".docx";
  docx.Packer.toBuffer(build(profile, docx)).then((buffer) => {
    fs.writeFileSync(output, buffer);
    console.log("Profile written: " + output);
  });
}

function build(profile, d) {
  const org = profile.organization || {};
  const accent = (org.accent_color || "2A6F97").replace("#", "");
  const INK = "222222", MUTED = "6B6B6B", FONT = "Calibri";
  const run = (text, opts = {}) => new d.TextRun({ text, font: FONT, size: 22, color: INK, ...opts });
  const para = (children, opts = {}) => new d.Paragraph({ spacing: { after: 140, line: 276 }, children, ...opts });
  const cite = (ids) => (ids && ids.length ? run(" [" + ids.join(", ") + "]", { size: 16, color: MUTED }) : null);
  const claim = (c) => [run(c.text), run(MARK[c.confidence] || "", { italics: true, color: MUTED }), cite(c.sources)].filter(Boolean);
  const heading = (text) => new d.Paragraph({
    heading: d.HeadingLevel.HEADING_2, spacing: { before: 320, after: 120 },
    children: [new d.TextRun({ text, font: FONT, size: 28, bold: true, color: accent })],
  });

  const subject = profile.subject || {};
  const body = [
    new d.Paragraph({ heading: d.HeadingLevel.TITLE, spacing: { after: 80 },
      children: [new d.TextRun({ text: subject.full_name, font: FONT, size: 48, bold: true, color: INK })] }),
    para([run("Prospect research profile", { color: MUTED })], {
      border: { bottom: { style: d.BorderStyle.SINGLE, size: 12, color: accent, space: 4 } }, spacing: { after: 240 } }),
    para([run("Prepared: ", { bold: true }), run(profile.prepared_on + (profile.prepared_by ? " by " + profile.prepared_by : ""))]),
    para([run("Purpose: ", { bold: true }), run(profile.purpose)]),
    para([run("Identified by: ", { bold: true }), run((subject.identifiers || []).join("; "))]),
    para([run("Identity confidence: ", { bold: true }), run(subject.identity_confidence
      + (subject.identity_notes ? ". " + subject.identity_notes : ""))]),
    para([run("Every statement below carries the number of its source. Statements marked (reported) or (estimate) "
      + "are not confirmed. Verify before using any of this in outreach.", { italics: true, color: MUTED })]),
  ];

  for (const [key, title] of SECTIONS) {
    const claims = (profile.sections || {})[key] || [];
    if (!claims.length) continue;
    body.push(heading(title));
    for (const c of claims) {
      body.push(LIST_SECTIONS.has(key)
        ? para(claim(c), { numbering: { reference: "bullets", level: 0 }, spacing: { after: 80, line: 276 } })
        : para(claim(c)));
    }
  }
  if ((profile.gaps || []).length) {
    body.push(heading("What was not found"));
    for (const g of profile.gaps) body.push(para([run(g)], { numbering: { reference: "bullets", level: 0 } }));
  }
  body.push(heading("Sources"));
  for (const s of profile.sources || []) {
    const where = s.type === "internal" ? s.description : s.url;
    body.push(para([run("[" + s.id + "] ", { bold: true }),
      run([s.publisher, s.title].filter(Boolean).join(". ") + ". "), run(where + " ", { color: MUTED }),
      run("(" + s.type + ", checked " + s.accessed + ")", { color: MUTED, size: 18 })], { spacing: { after: 80 } }));
  }

  const small = (children) => new d.Paragraph({ children });
  const foot = (text) => new d.TextRun({ text, font: FONT, size: 16, color: MUTED });
  return new d.Document({
    creator: org.name || "Prospect research",
    title: "Prospect research profile: " + subject.full_name,
    numbering: { config: [{ reference: "bullets", levels: [{ level: 0, format: d.LevelFormat.BULLET, text: "\u2022",
      alignment: d.AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] }] },
    sections: [{
      properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } } },
      headers: { default: new d.Header({ children: [small([foot((org.name ? org.name + "  |  " : "") + "Prospect research profile")])] }) },
      footers: { default: new d.Footer({ children: [new d.Paragraph({
        tabStops: [{ type: d.TabStopType.RIGHT, position: d.TabStopPosition.MAX }],
        children: [foot("Confidential. Internal use only."),
          new d.TextRun({ children: ["\tPage ", d.PageNumber.CURRENT, " of ", d.PageNumber.TOTAL_PAGES], font: FONT, size: 16, color: MUTED })] })] }) },
      children: body,
    }],
  });
}

main();
