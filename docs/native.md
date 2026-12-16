# Optional native provider

Use a dedicated empty directory under the intended local identity with a
private ACL on Windows or mode 0700 on Linux. Keep it outside the checkout
and agent profile. Keep storage on a trusted local volume. Add an alias to
servers in config.json, adjusting absolute paths.

```json
{
  "notes": {
    "command": "C:\\gateway\\.venv\\Scripts\\python.exe",
    "args": ["-I", "C:\\gateway\\native\\server.py", "--root", "C:\\GatewayLab"],
    "tools": {
      "list_files": "ask",
      "read_text": {"action": "ask", "arguments": {"name": {"values": ["demo.txt"]}}},
      "file_info": "ask",
      "status": "allow"
    }
  }
}
```

Read-only defaults include list_files, file_info, read_text, search_start,
search_next, search_stop and status. Only configured names become remote
tools. A literal search scans up to eight files per page, returns first
matching line numbers and expires in 60 s. Four search handles maximum.
A search can disclose matches in every eligible file even if read_text
has narrower grants. Keep it disabled unless the entire directory is in
scope. Limit the flat directory to 256 entries. Text files are UTF-8,
at most 64 KiB and use simple ASCII names with txt, md or csv extensions.

* Add --write and separate ask grants to enable create_text and edit_text.
  Creation refuses overwrite. Edits require the current SHA-256 and exactly
  one occurrence. The provider stages writes in the same directory and
  replaces the file. Metadata and per-file ACLs can change. Use a single
  writer. Digest validation is not an atomic compare-and-swap.
* Add --jobs and explicit grants for job_start, job_input, job_output and
  job_stop. Supported profiles are sha256 (cumulative digest) and json
  (line validation by Python). Start yields a process-local job handle.
  Send data with optional eof, read lines by offset, and stop to discard.
  Two children maximum, 60 s lifetime, 256 inputs up to 4096 bytes and a
  64-line output ring. Missed offsets fail. The worker runs the current
  Python interpreter with -I -S -u, minimal environment and fixed script.
  No arbitrary commands, inherited shell, PID input or GUI automation.
  Keep all handle-based methods on one synchronous connection.

No extra application dependencies beyond the existing MCP environment.
Path and size limits favor small predictable operations. General moves,
recursive directory trees, Office, PDF rendering, arbitrary REPLs and GUI
work are best delegated to separately reviewed specialized providers.
See [comparative measurements](research/practical.md) and [risks](../SECURITY.md).

## Managed setup and outcomes

Use `.\gateway.cmd add notes --native C:\GatewayLab` while stopped.
Optional `--write` and `--jobs` expose additional tools to the local
manager. Grant each tool separately. list_directories enumerates eligible
direct children. create_directory requires write mode, refuses replacement
and creates one child. For file access within that child, register it as
a separate workspace with explicit grants.

A successful native request includes request_state, state and duration_ms
in structuredContent. Process start reports running, with a job handle.
Pass only the handle as the job argument. Poll job_output until finished.
An exit_code appears only for an observed exit. A successful query can
return failed, cancelled or timed_out. The last 32 released handles retain
terminal metadata without output for the provider lifetime. Session loss
can leave the remote outcome unknown. Tool execution errors use MCP isError.
