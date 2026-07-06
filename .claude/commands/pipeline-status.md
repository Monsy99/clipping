Check what pipeline stages have been completed for a source video and what still needs to run.

If a filename was provided in $ARGUMENTS use it; otherwise ask the user for the source video filename.

Steps:
1. Run `clipforge ingest {filename}` and extract the `source_id` from the JSON output.
2. List files in `data/work/` and `data/out/` that match that source_id.
3. Report the pipeline status as a table:

| Stage | Status | Detail |
|-------|--------|--------|
| 1 Ingest | ✓ | source_id, duration |
| 2 Transcribe | ✓ / ✗ | word count if present |
| 3 Select | ✓ / ✗ | N candidates (show each: score, start–end, hook) |
| 3 Select (fresh) | ✓ / ✗ / — | N candidates if fresh file exists |
| 4 Reframe | ✓ / partial / ✗ | N of M clips reframed |
| 5 Caption | ✓ / partial / ✗ | N of M clips captioned |
| 6 Render | ✓ / partial / ✗ | N renders across M clips × 4 platforms |
| 7+8 Distribute | ✓ / ✗ | N bundle folders |

4. After the table, print the exact command to run next (the first incomplete stage).
   If everything is done, suggest running `clipforge distribute` with `--force-metadata` if they want fresh post copy.
