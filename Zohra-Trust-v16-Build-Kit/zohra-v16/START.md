# Zohra Trust | Claude Code handoff

Extract this folder into the root of StandardTouch/zohra_trust on version-16. Keep the existing CLAUDE.md. Start Claude Code from that repository, then paste the block below. The handoff contains requirements, a read-only audit helper and test specifications. It installs nothing.

```text
Implement the Zohra Trust ERPNext v16 company upgrade in this checkout. Read CLAUDE.md, ZOHRA_BUILD_SPEC.md in full, applicable change requests and all of zohra-v16/ before editing. Treat REQUIREMENTS.md as my approved change to section 11 for this project. Target the installed v16 versions despite older v15 wording. Preserve existing features. Check the actual branch and working tree, run the read-only audit, then follow BUILD.md in order. Begin with baseline checks and tests. Implement working software, including migrations, Desk UX and automated tests. Follow the repository's slice review checkpoints. At each checkpoint give me the diff summary, test evidence, unresolved cases and next slice. Record progress in zohra-v16/STATUS.md. Work on a local feature branch based on version-16, preserving my changes. Only use an explicitly verified disposable test site for writes. Never reset a site, alter live books, deploy or push. If the test site is uncertain, do static work and tell me exactly what remains blocked. No edits to Frappe or ERPNext core.
```

After reviewing a slice, use “Continue with the next slice in zohra-v16/BUILD.md. Read STATUS.md first and rerun affected tests.” Keep this folder until the release checklist is complete.

Reviewed baseline 8e08b66 on version-16, Frappe 16.67.1 and ERPNext 16.64.0. Reconcile later changes in place. Do not reset to this commit. Local bench observed at ~/Desktop/frappe-bench-v16. The name zohra-v16-test.localhost is a candidate only. Check that it is isolated and disposable before use.

## Codex alternative

For a Codex build, open the same repository and use the identical implementation prompt above, explicitly including CLAUDE.md as project guidance. Use one builder at a time.

For independent review, paste this instead.

```text
Review the Zohra Trust implementation against zohra-v16/REQUIREMENTS.md, BUILD.md, ACCEPTANCE.csv and the existing business specification. Compare the feature branch and working tree against version-16. Do not modify files. Trace every change of company, including two tabs, direct URLs, generated ledgers, shared master defaults, custom APIs, export and PDF paths. Verify role checks, test quality, existing accounting totals and migration reversibility. Give severity-ranked findings with file and line, reproduction steps and smallest suggested fix. Distinguish executed evidence from static analysis. Identify every untested surface. Never write to live sites.
```
