# Evidence

One audit file for each run, for example `RUN-01.jsonl`. Use the same id in `run_id` in [runs_log.csv](../runs_log.csv).

If you start the server from MCP Inspector without HTTP, the lines go to `logs/audit.jsonl`, even if `AUDIT_LOG` is set
in your terminal. A value in `.env` still works.

Check each file before you commit it. The server removes tokens, but the arguments hold the text that the agent sent.
