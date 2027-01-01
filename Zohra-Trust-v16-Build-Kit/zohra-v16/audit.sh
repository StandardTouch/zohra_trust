#!/usr/bin/env bash
# Run from repository root. Reads tracked source only, never touches a site.
set -eu
test -f zohra_trust/utils/active_company.py || { echo "Run from the version-16 app root"; exit 1; }
git status --short --branch
git log -1 --oneline
scan() {
  printf '\n## %s\n' "$1"
  git grep -nE "$2" -- 'zohra_trust/*.py' 'zohra_trust/*.js' ':!zohra_trust/tests/**' || test "$?" = 1
}
scan 'Company context and defaults' 'X-Zohra-Company|zohra_company|get_active_company|company_field|get_user_default|parent_company|home_unit'
scan 'Review ownership at each direct read or generated write' 'frappe\.(get_all|db\.(sql|get_value|exists|set_value)|qb|enqueue)|ignore_permissions|@frappe.whitelist'
scan 'Reports and delivery paths' 'get_print|pdf_bytes|printview|query_report|response.filecontent|permission_query_conditions|has_permission'
