# Post-mortem: two QuickBooks clients, one token

**Date:** 2026-12-13. **Impact:** none in the end. It was caught before the first MCP run, so no token was lost and no data was corrupted. Had it run, the desk would have lost its QuickBooks connection until someone re-authorized the app by hand.

## What happened

The desk talks to QuickBooks through its own small client (`apdesk/qbo.py`). For the MCP comparison, the benchmark also launches Intuit's QuickBooks MCP server against the same sandbox company, with the same Intuit app.

Both clients use OAuth refresh tokens, and Intuit rotates them: a refresh returns a new refresh token, and the old one stops working soon after. Our client stores its token as JSON in `.qbo_tokens.json`. The setup guide (`.env.example`) pointed the MCP server's `QUICKBOOKS_TOKEN_STORE_PATH` at that same file, so that both clients would share one token.

Reading the MCP server's source before the first run showed that it treats that path as a dotenv file. On rotation it rewrites `QUICKBOOKS_REFRESH_TOKEN=` and `QUICKBOOKS_REALM_ID=` lines in it. The benchmark passed every `QUICKBOOKS_*` variable through to the server, so the first rotation would have written dotenv lines into our JSON file. The desk's next QuickBooks call would then have failed to parse its token store. The token it needed would have been sitting in that file in a format it can't read, and the old one would already be retired.

## Why it happened

The same environment variable name meant two different things to two clients, and nothing checked the format. Sharing one store looked like the safe way to keep the clients from retiring each other's tokens, and it would have been, if both had read it the same way.

## The fix

The MCP server now gets its own store (`.qbo_mcp.env`, gitignored, mode 600) in the format it expects. The benchmark writes our current refresh token into it before each server start. When the server exits, any token it rotated to is copied back into `.qbo_tokens.json`. One grant, one current token, two files that each client reads correctly (`backend/apdesk/tools_ab/run_ab.py`, `with_tools`). The setting is gone from `.env.example`, because the benchmark now sets it.

The same first run turned up a second problem: the installed MCP Python SDK names its fields `next_cursor` and `input_schema`, not `nextCursor` and `inputSchema`, so listing the server's tools failed. The fix was renaming two attributes.

## What I'd do the same way next time

- Read the source of any third-party client that will hold a production credential before running it, especially how it stores and rotates tokens.
- Give each client its own credential store. Hand the current token between them at the boundary, rather than sharing one file.
- Better still, use a separate OAuth app for each client, so neither can retire the other's token. Intuit allows several apps per company. I didn't do it here only because the sandbox setup was already done.
