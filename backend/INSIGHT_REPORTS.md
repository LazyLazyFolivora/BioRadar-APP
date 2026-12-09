# Insight reports

The web reader uses the shared mobile gateway and its existing Bearer session. All routes are under `/api/v1/mobile/daily`.

| GET route | Response data |
| --- | --- |
| `/issues` | `issues` with the published daily issue dates |
| `/issues/{issue_date}` | `issue` with report sections, cards and evidence references |
| `/evidence/{evidence_id}` | `evidence` with source and version metadata |
| `/journals` | `issues` with published journal IDs, months and titles |
| `/journals/{journal_id}/pdf` | Inline PDF for a published journal |

Weekly and monthly views aggregate published daily issues in the web reader.

Set `RADAR_INSIGHT_REPORTS_DIR` to a server-managed directory readable by the gateway. Put each journal PDF at `<id>.pdf`. Upload PDFs first, then atomically replace `published.json` to make the new entries visible. Use a new journal ID when replacing a PDF. The directory should be outside the public static file root. The application exposes read endpoints only.

```json
{
  "issues": [
    {
      "date": "2026-12-01",
      "sections": [
        {
          "id": "clinical",
          "title": "临床",
          "cards": [
            {
              "id": "card-example",
              "title": "临床登记更新",
              "summary": "登记版本发生变化。",
              "facts": [{"text": "登记版本发生变化。", "evidenceIds": ["evidence-example"]}]
            }
          ]
        }
      ]
    }
  ],
  "evidence": [
    {
      "id": "evidence-example",
      "label": "官方登记快照",
      "capturedAt": "2026-12-01T06:00:00+08:00"
    }
  ],
  "journals": [
    {"id": "think-tank-2026-11", "month": "2026-11", "title": "智库月报 2026 年 11 月"}
  ]
}
```

An unconfigured directory or a missing manifest yields empty indexes. Unpublished IDs return 404. A malformed manifest or an unavailable published PDF returns 503.
