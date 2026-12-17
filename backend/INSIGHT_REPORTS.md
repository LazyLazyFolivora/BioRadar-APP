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

## Report sources and publication

The weekly and monthly HTML reports read the `issues` and `evidence` collections in
`RADAR_INSIGHT_REPORTS_DIR/published.json`. The reader groups issues by Monday through
Sunday or by calendar month and deduplicates cards by ID. A day without a published
issue means the period has no published coverage for that day. The think-tank monthly
journal uses the separate `journals` index and its uploaded PDFs.

The scheduler and research rules write briefs and topic reports to the shared content
database. Approval makes platform content available through the feed or topic APIs.
There is currently no publication step that copies those records into the insight
catalog. Creating or approving a research task does not create a weekly or monthly
insight issue.

For a future publishing bridge, use published platform briefs and public topic
reports as candidates. Use the Beijing publication date for the issue date and
retain event and source disclosure dates on the cards. Select across regulatory,
industry, clinical and research topics. Deduplicate the same event across updates
and topics with a stable event key, retaining complementary evidence rather than
counting each mention as a separate event. Exclude drafts, private content, demo
content and withdrawn revisions. Retain the source document, reference location,
revision and evidence IDs. Require editorial approval before updating the catalog.
This handoff can reuse the existing reader endpoints and avoid invoking report
generation again for every week or month.

## Publish a think-tank journal

1. Set `RADAR_INSIGHT_REPORTS_DIR` to the existing catalog directory, outside the public static file root. Grant the gateway service account read and write access to the directory and restart the gateway after changing the setting.
2. If the admin domain has a separate reverse proxy, allow up to 25 MiB at `POST /api/v1/admin/journals`. The repository's native Nginx template includes this setting. Check any external ingress size limit when it fronts the same endpoint.
3. Sign in at `/admin/#journals`, fill in the month and title, select a PDF, and confirm publication. This makes the file available to signed-in readers under **洞察报告 → 智库月报**.

The admin-only routes are `GET /api/v1/admin/journals` (configuration, upload size limit and published index) and `POST /api/v1/admin/journals?month=YYYY-MM&title=…` (raw `application/pdf` request body, maximum 25 MiB). The server checks the PDF header and end marker, writes the file, then atomically updates the catalog under a lock. A retry with the same month, title and PDF returns the existing publication. A different publication for an occupied month returns 409. Successful publications are logged with the administrator, month and ID.

File-based maintenance is still supported. Put a journal at `<id>.pdf`, then atomically replace `published.json`. Keep existing daily issues and evidence in the manifest. Coordinate manual edits with admin publication so both update the same catalog in turn. Use a new journal ID when manually replacing a PDF.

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
