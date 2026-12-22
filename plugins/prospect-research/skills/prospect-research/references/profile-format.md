# Profile format

A profile is one JSON file. `scripts/check_profile.py` checks it and
`scripts/generate_profile.js` turns it into a Word document.

The person in this example is invented, and so are the sources.

```json
{
  "organization": { "name": "Example Org", "cause_areas": ["early literacy", "youth education"], "accent_color": "2A6F97" },
  "purpose": "Qualify for the year-end major-gifts campaign",
  "prepared_by": "Development operations",
  "prepared_on": "2026-12-22",
  "subject": {
    "full_name": "Dana Whitfield",
    "identifiers": ["Founder and former CEO of Northbank Logistics", "Based in Portland, Oregon"],
    "identity_confidence": "high",
    "identity_notes": ""
  },
  "sections": {
    "biography": [
      { "text": "Dana Whitfield founded Northbank Logistics in 2009 and led it until its sale in 2023.",
        "sources": [1, 2], "confidence": "confirmed" }
    ],
    "career_and_leadership": [
      { "text": "Board member, Rivers Trust of Oregon (2021 to present).", "sources": [3], "confidence": "confirmed" }
    ],
    "capacity": [
      { "text": "A regional business journal reported that Northbank Logistics sold for about $120 million in 2023; Whitfield's share was not disclosed.",
        "sources": [2], "confidence": "reported" },
      { "text": "On that basis, capacity for a multi-year gift is estimated in the range of $100,000 to $500,000.",
        "sources": [2], "confidence": "estimated" }
    ],
    "philanthropy": [
      { "text": "The Whitfield Family Foundation reported grants of about $1.1 million in its 2025 filing, mostly to environmental causes.",
        "sources": [4], "confidence": "confirmed" }
    ],
    "cause_connections": [
      { "text": "No public information found." }
    ],
    "relationship_paths": [
      { "text": "A current board member served with Whitfield on the Rivers Trust board.", "sources": [5], "confidence": "reported" }
    ]
  },
  "gaps": ["No published wealth estimate.", "No public statements about international giving."],
  "sources": [
    { "id": 1, "type": "organization", "publisher": "Northbank Logistics", "title": "Our history", "url": "https://example.com/about", "accessed": "2026-12-22" },
    { "id": 2, "type": "news", "publisher": "Example Business Journal", "title": "Northbank Logistics acquired", "url": "https://example.org/news/northbank", "accessed": "2026-12-22" },
    { "id": 3, "type": "organization", "publisher": "Rivers Trust of Oregon", "title": "Board of directors", "url": "https://example.org/board", "accessed": "2026-12-22" },
    { "id": 4, "type": "filing", "publisher": "Whitfield Family Foundation", "title": "Annual return, 2025", "url": "https://example.org/filings/2025", "accessed": "2026-12-22" },
    { "id": 5, "type": "internal", "title": "Requester's note", "description": "Told to the researcher by the requesting gift officer", "accessed": "2026-12-22" }
  ]
}
```

## Fields

| Field | Required | Notes |
|---|---|---|
| `organization.name`, `cause_areas`, `accent_color` | no | Name and colour appear in the document |
| `purpose` | yes | Why the profile was requested |
| `prepared_on` | yes | `YYYY-MM-DD` |
| `subject.full_name` | yes | |
| `subject.identifiers` | yes | At least two |
| `subject.identity_confidence` | yes | `high`, `medium` or `low`. `low` fails the check. `medium` needs `identity_notes`. |
| `sections` | yes | See below |
| `gaps` | no | What was looked for and not found |
| `sources` | yes | `id`, `type`, `title`, `accessed`; `url` unless the type is `internal`, which needs `description` |

## Sections

`biography`, `capacity`, `philanthropy` and `cause_connections` are required. The
others are `career_and_leadership`, `education`, `family`, `interests`, `recognition`,
`media` and `relationship_paths`. Leave a section out when there is nothing to say.

Each claim is `{ "text", "sources", "confidence" }`. A claim whose text is
"No public information found." needs neither sources nor confidence.

Source types: `filing`, `news`, `trade`, `organization`, `social`, `aggregator`,
`internal`. Confidence: `confirmed`, `reported`, `estimated`.
