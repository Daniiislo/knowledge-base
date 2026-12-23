# Kiểm kê điều tra và kiểm toán thiếu sót của Knowledge Builder

> Đặc tả tính năng · 2026-12-23 · Bản chỉnh sửa có giới hạn về độ đầy đủ cho luồng Knowledge Builder. [Bản gốc tiếng Anh (có thẩm quyền)](2026-12-23-builder-completeness-audit.md).

Trạng thái: được chủ sở hữu cho phép triển khai cục bộ theo định hướng cải thiện độ đầy đủ thực tế của KB; giữ nguyên cổng nghiệm thu G1–G8, ngưỡng, bộ chạy/chấm điểm đóng băng và ranh giới rà soát hiện có.

## Thẩm quyền kiến trúc và phạm vi

Đặc tả này tuân theo [kiến trúc sản phẩm chuẩn](../PRODUCT_DESIGN.md#architecture-authority-and-reading-order), [quyết định xây dựng tri thức quy tắc nghiệp vụ từ mã nguồn](../decisions/2026-12-17-kb-business-rule-builder.md), và [đặc tả thí điểm đã phê duyệt](2026-12-22-source-map-agent-utility.md).

- **Năng lực người dùng cuối được hỗ trợ:** Người bảo trì và tác nhân lập trình sử dụng trang tri thức đã rà soát sẽ nhận được bản nháp đi kèm hồ sơ gọn nhẹ, truy vết được về từng nguồn mã, kiểm thử, cấu hình và tài liệu đã phê duyệt nào được kiểm tra, trích dẫn, loại trừ hay còn khoảng trống mở trước khi rà soát, giảm bỏ sót âm thầm các điều kiện quyết định, ngoại lệ và quy tắc chỉ có trong tài liệu.
- **Trong phạm vi:** Bổ sung danh mục kiểm kê nguồn xác định trong `prepare_evidence` / `prepare_draft`, chế độ điều hướng tùy chọn `prepare --view overview` (mặc định giữ nguyên `full`), hợp đồng riêng tư gọn nhẹ `investigation`, hợp đồng phong bì phản hồi đơn bất biến `builder_envelope` (`split_builder_envelope` / `--envelope`) cùng lệnh bàn giao `unpack-builder` cho builder chỉ đọc không có shell, bước kiểm tra kiểm toán thiếu sót trong `validate_draft` / `validate-draft`, và làm rõ quy trình bắt buộc cùng đủ các trường khẳng định trong kỹ năng `build-knowledge` đã cài đặt và tài liệu định dạng bản ghi.
- **Ngoài phạm vi:** Thay đổi cổng hay ngưỡng G1–G8, sửa bộ chạy/chấm điểm đóng băng, sửa bộ điều hợp trình biên dịch, đổi lược đồ bản đồ nguồn, thêm luồng nhiều tác nhân, thêm biểu thức chính quy theo ngôn ngữ để giả lập chứng minh đầy đủ ngữ nghĩa, đổi lược đồ snapshot/reader, hoặc thay đổi quy tắc loại trừ nguồn `support-only`.

## Vấn đề cần giải quyết

Bằng chứng chạy thực tế phạm vi chính và kiểm tra mã nguồn hiện tại cho thấy ba khoảng trống cấu trúc:

1. **Bỏ sót âm thầm nguồn đã phê duyệt:** `validate_draft(draft, catalog)` kiểm tra lược đồ, định vị, loại khẳng định, đối xứng mâu thuẫn và liên kết khoảng trống, nhưng chấp nhận bản nháp chỉ trích dẫn một phần nhỏ nguồn mà bỏ qua âm thầm các tài liệu, kiểm thử, tệp cấu hình hoặc tệp mã chưa lập bản đồ còn lại.
2. **Gói bằng chứng phẳng lớn thiếu kiểm kê theo nguồn và cảnh báo cắt tài liệu:** `prepare_evidence` xuất danh sách phẳng các vị trí khớp (hơn 5.000 dòng với 94 nguồn) bị giới hạn ở `TEXT_LIMIT = 20` mỗi nguồn mà không hiển thị trạng thái đã/chưa lập bản đồ, tổng số đơn vị mỗi nguồn hay khoảng trống riêng cho tài liệu bị cắt ngắn.
3. **Thiếu bước kiểm toán thiếu sót và hợp đồng xuất cho builder chỉ đọc:** Kỹ năng `build-knowledge` chỉ nhắc kiểm tra quyền, cấu hình, nhánh từ chối, ngoại lệ và kiểm thử bằng văn xuôi, thiếu sổ cái điều tra bắt buộc, danh sách chiều quyết định, bước kiểm toán thiếu sót cuối cùng và phong bì phản hồi đơn cho máy chủ builder không có quyền ghi tệp.

## Hợp đồng đầu vào và đầu ra giữa các thành phần

### 1. Trường bổ sung `investigation_inventory` và `investigation_template` gọn nhẹ (`prepare_evidence`, `prepare_draft`)

- **Bên tạo:** `tools/knowledge_base/build/evidence.py` (`prepare_evidence`) và `tools/knowledge_base/build/drafts.py` (`prepare_draft`), qua CLI `prepare` và `build-knowledge/run.py`.
- **Bên tiêu thụ:** Kỹ năng máy chủ `build-knowledge` và thư mục làm việc riêng tư của builder.
- **Tương thích ngược:** Giữ nguyên toàn bộ trường gói hiện có (`schema`, `capability_id`, `query`, `source_manifest_digest`, `map`, `sources`, `evidence`, `gaps`, `truncated`, `draft_template`).
- **Giữ kích thước gói có chặn trên và hiển thị rõ cắt tài liệu:** Giữ nguyên `TEXT_LIMIT = 20` cho mọi nguồn thay vì nới giới hạn tùy tiện; khi một nguồn `document` có nhiều khối khớp hơn `TEXT_LIMIT`, `prepare_evidence` phát khoảng trống tường minh `{"code": "document_text_truncated", "source_id": ..., "detail": ...}` để builder đọc trực tiếp bản trích tài liệu.
- **Trường bổ sung:**
  - `investigation_inventory`: một mục gọn cho mỗi nguồn đã đăng ký (theo thứ tự catalog): `{source_id, kind, sha256, version, map_status, map_hits, text_hits, text_matches_total, text_truncated, unit_count, priority_reason}`.
    - `map_status` nhận `not_applicable` cho tài liệu, `mapped` cho tệp có trong bản đồ, `unmapped` khi thiếu bản đồ hoặc bị bỏ qua, và `unknown` khi bản đồ cũ thiếu thông tin nguồn gốc.
    - Không chứa nội dung nguồn thô, đường dẫn gốc hay khẳng định `verified`.
  - `investigation_template` (do `prepare_draft` thêm): khung JSON phiên bản 1 gọn nhẹ điền sẵn các tài liệu hạng nhất trong `sources`, danh sách `excluded_groups` rỗng để gom các tệp không phải tài liệu bị loại trừ theo lý do chung, đủ 8 chiều quyết định và `omissions_audit`.
- **Chế độ xem điều hướng tùy chọn (`view="overview"`, CLI `prepare --view overview`, mặc định `full`):**
  - Mặc định `view="full"` (hoặc bỏ qua `--view`) giữ nguyên hoàn toàn cấu trúc gói, định dạng JSON thụt lề và hợp đồng stdout CLI hiện có để tương thích ngược tuyệt đối.
  - `view="overview"` chạy đúng toàn bộ bước đọc nguồn, đọc kiểm tra đồng thời, duyệt bản đồ, tìm văn bản, thu thập khoảng trống và lập kiểm kê như `full`, đồng thời giữ nguyên `schema`, `capability_id`, `query`, `source_manifest_digest`, `map`, toàn bộ `gaps` không cắt giảm (gồm cả `document_text_truncated` và `source_not_mapped`), `truncated`, toàn bộ `investigation_inventory` (giữ đủ `sha256`, `version`, `map_status`, số lần khớp và cờ cắt ngắn của mọi nguồn), `draft_template` và `investigation_template`.
  - `overview` ghi tường minh `"view": "overview"`, `"navigation_only": true"`, `"evidence_omitted": true` và `"omitted_evidence_count": <int>` (bằng đúng `len(full["evidence"])`), đồng thời lược bỏ danh sách `"evidence"` cồng kềnh và mảng `"sources"` trùng lặp vốn đã có trong `investigation_inventory`.
  - Lệnh CLI `prepare --view overview` dùng tùy chọn ghi JSON gọn cục bộ theo từng mục trên một dòng (giữ nguyên tạo tệp độc quyền, UTF-8/LF, sắp xếp khóa và độ dài dòng ngắn an toàn cho công cụ đọc theo dòng) mà không thay đổi `canonical_digest`, kiểm tra bảo mật hay bộ tuần tự hóa chung của các lệnh khác.
  - `overview` chỉ là siêu dữ liệu điều hướng—không bao giờ là khẳng định đầy đủ; builder vẫn phải truy xuất ID nguồn/định vị bằng chứng qua đọc có giới hạn các nguồn/bản trích đã duyệt và truy vấn bản đồ/văn bản, và chỉ gọi `--view full` khi thực sự cần. Không bao giờ bỏ tài liệu hay giới hạn số lượng `gaps`.

### 2. Bản ghi riêng tư gọn nhẹ `investigation` và `builder_envelope` (`contracts.py`, `drafts.py`)

- **Hai đường tạo (cùng quy trình và quy tắc):**
  1. **Luồng `build-knowledge` cài đặt có quyền ghi tệp:** ghi riêng tư `draft.json` và `investigation.json` (kèm `draft_digest` 64 ký tự hex chuẩn) rồi chạy `validate-draft --catalog ... --draft ... --investigation ... --output ...`.
  2. **Máy chủ builder chỉ đọc một phản hồi (ví dụ bộ chạy đánh giá tương lai không có shell ghi tệp):** trả về MỘT đối tượng JSON bất biến theo `builder_envelope`: `{"schema": 1, "draft": <draft>, "investigation": <investigation>}` trong đó `investigation.draft_digest` có thể mang giá trị `"pending_envelope_binding"` (chỉ cho phép trong `builder_envelope`, bị từ chối ở `investigation.json` độc lập).
     - **Bất biến và ràng buộc chấm điểm (cho bộ chạy tương lai, không sửa bộ chạy/chấm điểm đóng băng hiện tại):** Khóa nguyên vẹn byte phản hồi thô (`raw_sha256`), gắn `output_digest` phiên vào phản hồi khóa đó, tách `(draft, investigation)` xác định bằng `split_builder_envelope(envelope)` (gán `investigation["draft_digest"] = canonical_digest(draft)` mà không sửa một byte nào của `draft`, không sửa ngầm lần hai), rồi chạy `validate-draft --catalog ... --envelope <raw-response> --output ...`.
- **Lược đồ `investigation` gọn nhẹ (`schema: 1`, hoàn toàn riêng tư, không xuất vào snapshot):**
  - Mức đỉnh: `schema`, `capability_id`, `source_manifest_digest` (ràng buộc mật mã toàn bộ `sha256` của mọi nguồn trong catalog), `draft_digest`, `sources`, tùy chọn `excluded_groups`, `dimensions`, `omissions_audit`.
  - `sources[]`: `{source_id, disposition, reason}` cùng các trường tùy chọn `sha256` (được kiểm tra nếu có), `claim_ids`, `gap_ids`, `inspected_locators` (mảng rỗng có thể lược bỏ để gọn đầu ra). `disposition` thuộc `{cited, inspected_no_claim, excluded, unresolved}`.
  - `excluded_groups[]` (tùy chọn): danh sách gọn `{source_ids: [...], reason}` gom các tệp không phải tài liệu loại trừ vì cùng lý do (tránh phình token đầu ra với hàng chục tệp DTO/dự án không liên quan). Nguồn `document` **bị cấm** xuất hiện trong `excluded_groups` và không được đặt `excluded`.
  - `dimensions[]`: đủ 8 chiều quyết định năng lực bắt buộc (`prerequisites_permissions`, `configuration_settings`, `blockers_denied_paths`, `exceptions_bypasses`, `outcomes_runtime_dependencies`, `document_policy_rationale`, `cross_source_conflicts`, `tests_and_verification_limits`), mỗi mục `{dimension, status, reason}` (`checked`, `open_gap`, `not_applicable`) kèm các trường tùy chọn `claim_ids`, `gap_ids`, `inspected_locators`.
  - `omissions_audit`: `{performed, checked_all_documents, checked_unmapped_sources, checked_denied_and_exception_paths, checked_conflicts, open_gap_ids, notes}`.

### 3. Kiểm tra bản nháp gắn kết điều tra (`validate_draft`, `validate-draft --investigation | --envelope`)

- **Tương thích ngược nhưng không cho bỏ qua âm thầm:** `--investigation` / `--envelope` vẫn tùy chọn cho bên gọi cũ, nhưng `validate_draft` luôn xuất `investigation_status` (`"checked"` hoặc `"not_provided"`) và stdout CLI luôn xuất `"investigation_checked": true|false`. Kỹ năng `build-knowledge` cài đặt bắt buộc `investigation_checked: true` cho mọi bàn giao bản nháp mới để người rà soát không bao giờ nhận nhầm bản nháp chưa kiểm toán.
- **Các phát hiện từ chối khi kiểm tra (`eligible_for_review: false`, `status: "invalid"`):**
  - `investigation_stale_manifest`, `investigation_draft_mismatch`, `missing_source_disposition` (bất kỳ nguồn nào thiếu khỏi `sources ∪ excluded_groups`), `unknown_investigation_source` (chặn nguồn ngoài catalog hoặc `support-only`), `stale_source_hash` (khi `sha256` trên dòng bị lệch), `cited_source_mismatch`, `unknown_investigation_claim`, `unknown_investigation_gap`, `stale_investigation_locator` (kiểm bằng `locate`), `document_not_inspected` (tài liệu bị đặt `excluded` hoặc đưa vào `excluded_groups`), `document_dimension_contradiction`, và `omissions_audit_incomplete`.
- **Tóm tắt bổ sung:** `investigation_summary` ghi `{investigation_digest, sources_total, by_disposition, excluded_groups_count, dimensions_by_status, open_gap_ids, omissions_audit_performed, proves_semantic_completeness: false}` (không chứa nội dung nguồn thô hay đường dẫn gốc).
- **Bất biến nhận thức:** Đạt kiểm tra chỉ chứng minh việc giải trình nguồn và định vị truy vết được; **không bao giờ** chứng minh đầy đủ ngữ nghĩa và **không bao giờ** tự nâng `question_coverage` lên `verified`.

- Khi có nguồn code/test/configuration và catalog chưa ghi coverage map đầy đủ, hiện hành, `checked_unmapped_sources` phải là true. Giá trị false làm omissions audit không hợp lệ; không âm thầm chấp nhận bước kiểm tra nguồn chưa hoàn tất.

### 4. Nhập nguồn thực tế theo phạm vi, đọc tài liệu nhập nguồn có điều kiện và làm rõ trường khẳng định trong `build-knowledge`

- Làm rõ `plugins/kb/skills/build-knowledge/SKILL.md` để bước đăng ký chấp nhận tệp được nêu đích danh hoặc các tệp nằm trong thư mục mã/tài liệu đã được người dùng phê duyệt (không bao giờ tự tìm ngoài phạm vi đã duyệt), chỉ hỏi một quyết định phân loại theo tập nguồn đã duyệt khi thiếu thẩm quyền dữ liệu (không đoán mức độ phơi bày mới), và tái sử dụng phiên bản Git/tài liệu cố định cùng ID kỹ thuật ổn định và nhãn không chứa đường dẫn thay vì hỏi người dùng từng tệp một.
- Quy định việc đọc `references/intake.md` là có điều kiện khi thực sự tạo/cập nhật catalog, đăng ký nguồn hoặc trích xuất tài liệu, tránh buộc đọc hướng dẫn không cần thiết khi đã có catalog chuẩn bị sẵn.
- Hướng dẫn luồng `build-knowledge` cài đặt chạy `prepare --view overview` trước (chỉ dùng `--view full` theo nhu cầu), tránh lặp lại chỉ dẫn đọc và tránh đọc lại tệp hoặc bản trích đã trả về đầy đủ.
- Liệt kê tường minh đủ 8 trường khẳng định bắt buộc (`id`, `text`, `kind`, `role`, `evidence_ids`, `locator_refs`, `decisive`, `conflicts_with`) trong cả `SKILL.md` và `references/records.md`, thêm ví dụ khẳng định không mâu thuẫn có `"conflicts_with": []` trong `records.md`, và khẳng định quy tắc lược bỏ mảng rỗng tùy chọn của `Investigation` không bao giờ áp dụng cho các trường khẳng định của `Draft`. Giữ nguyên kiểm tra nghiêm ngặt trong `contracts.py` (không chèn giá trị mặc định, không làm yếu lược đồ, không sửa phản hồi cũ).
- **Sửa đổi theo Lựa chọn A (2026-12-23, làm rõ ràng buộc có điều kiện của sổ cái và vòng kiểm tra giới hạn của tác giả):**
  - Giữ nguyên hợp đồng nghiêm ngặt về độ phủ nguồn, đủ 8 chiều quyết định và kiểm toán thiếu sót trong `contracts.py` và `drafts.py`, không chèn giá trị mặc định và không nới lỏng ngưỡng.
  - Tài liệu hóa tường minh mọi bất biến có điều kiện của `Investigation` trong `SKILL.md` và `references/records.md` (kèm ví dụ `inspected_no_claim` có `inspected_locators` hợp lệ trong `records.md`): `cited` bắt buộc `claim_ids` (và chỉ `cited` được liệt kê `claim_ids`), `inspected_no_claim` bắt buộc `inspected_locators` hợp lệ từ lần đọc thật, `unresolved` bắt buộc `gap_ids`, chiều `checked` cần `claim_ids` hoặc `inspected_locators`, `open_gap` cần `gap_ids`, `not_applicable` cấm `claim_ids`, và `omissions_audit.checked_unmapped_sources` phải là `true` khi có nguồn không phải tài liệu chưa có bản đồ `current`. Chỉ được lược bỏ mảng rỗng tùy chọn khi mảng đó không bắt buộc theo điều kiện.
  - Máy chủ đăng nhập thực giữ nguyên Phương án 1 (`python -I -S "<installed>/run.py" validate-draft` trong thư mục làm việc riêng) cho vòng tự kiểm tra cấu trúc có giới hạn của tác giả (`<= 3` lượt kiểm tra trong một phiên builder trước khi khóa bản nháp hợp lệ đầu tiên). Nghiêm cấm bịa định vị cho tệp chưa đọc, bật cờ kiểm toán khi chưa đọc bằng chứng hoặc thử lại kết quả rà soát ngữ nghĩa. Qua kiểm tra công cụ không chứng minh đã đọc bằng chứng; bắt buộc đối chiếu nhật ký đọc nguồn.
  - Môi trường benchmark chỉ đọc dùng sidecar MCP riêng tư `kb_validate_envelope` nằm ngoài phạm vi sản phẩm (không sửa engine/lược đồ sản phẩm), gọi đúng `split_builder_envelope` và `validate_draft` đóng băng với catalog cố định, kiểm tra mã băm catalog/nguồn trước và sau, tối đa `3` lượt trong một phiên `600s`, lưu bất biến nối tiếp mọi lần thử, chỉ trả lỗi/phát hiện an toàn và giữ nguyên các thất bại một lượt lịch sử ở trạng thái `FAILED`.
- **Sửa đổi chỉ ở tài liệu/prompt về phạm vi ngữ nghĩa và giao đủ khối tài liệu (2026-12-23, không đổi lược đồ/engine/ngưỡng):**
  - Mọi khẳng định điều kiện có thể xuất bản độc lập (`prerequisite`, `blocker`, `exception` hoặc `outcome`) phải tự đúng khi đọc riêng lẻ bằng cách giữ nguyên điều kiện kích hoạt/cờ bật tắt và các nhánh ngoại lệ/vượt qua áp dụng ngay trong nội dung khẳng định, kể cả khi có khẳng định `exception` anh em mô tả nhánh vượt qua đó (chỉ minh họa bằng ví dụ tổng hợp chung trong `references/records.md`).
  - Các bản trích tài liệu đã phê duyệt (`extracts/<id>.json`) phải được đọc theo cửa sổ có giới hạn cho tới hết khối cuối cùng và siêu dữ liệu kết thúc, đối chiếu số khối nhận được với `unit_count` trong `investigation_inventory`. Nếu một lần đọc chạm giới hạn ký tự (ví dụ 40.000 ký tự) trước dòng kết thúc yêu cầu, lần đọc tiếp theo phải tiếp tục từ sau **dòng đầy đủ cuối cùng thực sự được giao** thay vì sau dòng kết thúc yêu cầu. Trích dẫn một đoạn văn không chứng minh đã kiểm tra toàn bộ tài liệu; nếu bản trích nào chỉ được giao một phần hoặc bị cắt ngắn, không tuyên bố đã phủ tài liệu hay đặt `checked_all_documents: true`—phải ghi `unresolved` kèm khoảng trống độ phủ tường minh.
  - Không thêm bảng tuần tự hóa, trường lược đồ mới, tăng giới hạn gói bằng chứng, yêu cầu đọc toàn bộ mã nguồn hay thay đổi bộ kiểm tra/harness.

## Ranh giới bảo mật và dữ liệu

### 5. Kiểm tra quy tắc bị thiếu trước review (chủ sở hữu duyệt, 2026-12-23)

Hai bản nháp dùng map ứng viên ở hai holdout đã nghỉ thiếu tổng cộng bảy ý bắt buộc. Nhật ký đọc cho thấy builder đã đọc nguồn chính của năm ý nhưng không ghi đủ. Với hai ý còn lại, nó chưa từng mở file và cũng không báo điều đó. Phần lớn chỗ mất là đoạn tài liệu: khi một đoạn được trích, cả tài liệu bị coi là đã xử lý. Không ý nào mất vì map thiếu cạnh.

- `validate_draft` luôn trả về `uncited_evidence`: `documents` liệt kê từng đoạn chưa claim nào trích, `sources` liệt kê từng file không phải tài liệu chưa claim nào trích. Danh sách chỉ có locator và ID. Nó không bao giờ đổi `status`, và danh sách rỗng không chứng minh đã đủ. Cả bảy ý bị thiếu đều có ít nhất một locator trong danh sách này.
- Skill giao danh sách cho một agent mới. Agent này trả về `missing`, `too_broad`, `unknown` hoặc `nothing` cho mọi mục. Tác giả kiểm tra kết quả rồi viết bản nháp và ledger mới. Một agent thứ ba hoặc một người thực hiện review. Chỉ có một vòng, và bản nháp đầu giữ nguyên.
- Thay đổi này không thêm lệnh, schema đầu vào hay dependency.

Lượt hồi quy trên hai bản nháp đó tìm được đầy đủ năm trong bảy ý và một phần của ý thứ sáu. Lượt này dùng model khác với builder ban đầu và các trường hợp đã biết, nên không phải nghiệm thu blind.

### 6. Trang gọn và claim nằm trong nguồn được duyệt (chủ sở hữu duyệt, 2026-12-23)

Capability blind đầu tiên cho thấy hai vấn đề. Trả lời từ KB tốn hơn đọc code, vì skill bắt reader mở trang, `coverage.json`, các file evidence và manifest, trong khi chúng lặp lại cùng các phát biểu. Một claim đã xuất bản còn suy ra kết quả phụ thuộc vào code ngoài nguồn được duyệt.

- Trang ghi mỗi phát biểu một lần, trên một dòng, kèm cơ sở, ID evidence và mâu thuẫn. Tiếp theo là trạng thái câu hỏi, gap và link evidence. File evidence giữ phiên bản và vị trí, và dẫn link tới phát biểu thay vì lặp lại. Reader cần các claim của một câu hỏi thì tìm trong `coverage.json`.
- Skill `ask` cho reader đọc trang một lần và chỉ mở file khác khi có nhu cầu được nêu rõ. `status.json` vẫn được đọc trước.
- Claim chỉ nói điều mà nguồn được trích đủ để kết luận. Kết quả còn phụ thuộc vào thứ chưa được duyệt sẽ thành gap. Bước kiểm tra quy tắc bị thiếu báo claim như vậy là `too_broad`, và reviewer loại nó kể cả khi nó có vẻ đúng.
- `coverage.json`, `inspect`, schema và review digest không đổi. Snapshot cũ vẫn hợp lệ và đọc được.

Xuất lại cùng nội dung đã review làm lượng văn bản skill yêu cầu đọc giảm từ khoảng 210.000 còn 34.000 ký tự. Đây là so sánh kích thước trên một capability đã dùng, không phải kết quả về token hay chất lượng.

### Sửa bước bàn giao envelope chạy được

Coordinator đã cài dùng `unpack-builder --catalog <catalog> --envelope <locked-response> --destination <new-private-directory>` trước review/export. Lệnh đọc byte có giới hạn một lần, từ chối JSON trùng key và catalog/draft/ledger không khớp, tạo thư mục mới theo cách exclusive. Đầu ra gồm `response.json` đúng byte gốc, `draft.json` giữ nguyên nội dung, `investigation.json` gắn hash và `response-binding.json` ghi cuối với hash raw/derived cùng `repairs_applied: false`. Từ chối thư mục đã tồn tại. Thư mục lỗi không có binding receipt là chưa hoàn tất, được giữ lại; caller chọn đích mới thay vì ghi đè. Validate cặp draft/ledger đã tách, review độc lập rồi đưa draft riêng cho `snapshot`. Envelope hoặc kết quả validation không phải draft snapshot. Lệnh không duyệt nội dung hoặc thay ràng buộc digest response/session đầu tiên.

- `investigation.json` và `builder_envelope` hoàn toàn riêng tư; không xuất ra snapshot cho reader.
- Tệp mã và tài liệu vẫn là dữ liệu không đáng tin cậy; mọi chỉ dẫn nhúng bị bỏ qua; nguồn `support-only` tiếp tục bị loại khỏi thẩm quyền KB.
- Tái sử dụng `read_source` và `locate` trong `tools/knowledge_base/intake/`. `plugins/kb/runtime/knowledge.py` tự động bắt buộc `-I -S`, Python 3.14 và đường dẫn tuyệt đối cho `--investigation` và `--envelope`.

## Giới hạn ngữ nghĩa còn lại và cách kiểm chứng bỏ sót thực tế về sau

- **Những gì đặc tả này không chứng minh:** Nhãn nguồn và chiều quyết định không tự chứng minh tính đúng hay đầy đủ ngữ nghĩa — mô hình vẫn có thể đọc sai một nhánh phức tạp, bỏ qua ngoại lệ tinh vi ngay trong tệp đã đánh dấu `cited`, hoặc loại trừ hời hợt một tệp chưa lập bản đồ. Thay đổi này cũng chưa chứng minh đạt G1–G8, tiết kiệm token hay mức tuân thủ của mô hình thực.
- **Cách kiểm chứng bỏ sót mù về sau:** Chạy đúng luồng kỹ năng đã cập nhật (dùng `SKILL.md` / hợp đồng `builder_envelope`, không dùng câu lệnh trung tính cũ bỏ qua sổ cái) trên phạm vi kiểm chứng mù được phê duyệt với cùng máy chủ/mô hình/ngân sách, so sánh tỷ lệ thu hồi khẳng định quyết định, tỷ lệ sai lệch trọng yếu, tỷ lệ nguồn gốc sai, cùng biến thiên token và thời lượng đo được mà không dùng đáp án ẩn làm gợi ý cài đặt.
