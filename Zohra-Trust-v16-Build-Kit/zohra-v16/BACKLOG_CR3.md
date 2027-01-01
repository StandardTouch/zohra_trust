# Change request 3: functionality not found in the code

Recorded on 27 December 2026 from reading the code at 8e08b66. Not part of the company-mode work. Paths are under `zohra_trust/`.

| CR3 item | State | Code reference |
|---|---|---|
| 1 Abstract switches `show_school_attendance`, `show_abstract_total` | Missing. A later product decision (spec 10.1) prints both columns blank, so confirm before building | `trust_operations/doctype/report_pack/report_pack.json` has no such field; `templates/report_pages/abstract.html:5` |
| 2 Letter date and place | Fields exist. `white-space: pre-line` on the letter body not found | `report_pack.json` (`letter_date`, `place`), `templates/report_pages/letter.html` |
| 3 `letter_text`, `appendix_h_text` on the pack; "Save as standing text" | Missing; the pages read the profile | `utils/report_pages.py:77-86` |
| 4 Submittable pack, `final_pdf`, `finalized_by`, `snapshot` | Missing | `report_pack.json` is not submittable |
| 5 Checks before submit, `ignore_warnings`, `override_reason` | Missing (preview warnings only) | `utils/report_pack.py` `info()` |
| 6 `result_sheet` link, `result_sheet_signatory` | Missing. Spec 10.1 later removed the signature line, so confirm the signatory part | `utils/report_pages.py` `result_sheet_page()` |
| 6 Officer address column | Present | `templates/report_pages/officer_bearers.html:10` |
| 7 Live preview, `preview_page` | Missing | `api/report_pack.py` has `pack_info`, `pack_pdf` only |
