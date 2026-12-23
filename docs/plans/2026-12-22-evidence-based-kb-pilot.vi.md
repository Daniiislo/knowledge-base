# Plan triển khai pilot KB có bằng chứng

> **Dành cho agent triển khai:** SUB-SKILL BẮT BUỘC: Dùng superpowers:executing-plans để làm từng task. Agent được giao phải đọc spec và plan; một tester độc lập phụ trách cả batch thống nhất, sau đó controller review. Không tạo reviewer riêng cho từng task.

**Mục tiêu:** Chứng minh source map giúp xây knowledge đúng, tái sử dụng từ code và tài liệu; reader phiên mới trả lời từ KB đã review mà không cần checkout.

**Kiến trúc:** Giữ binding riêng ngôn ngữ ở adapter hiện có. Thêm engine knowledge nhỏ dùng standard library cho hợp đồng bằng chứng, draft, snapshot bất biến và freshness; skill host tổng hợp và trả lời. Evaluator tách khỏi tool production, giữ đáp án holdout ngoài quyền implementer.

**Công nghệ:** Runtime Windows x64/Python 3.14 hiện có, Git, Roslyn/.NET references đã duyệt, Python standard library, Markdown/JSON, Codex là host đầu. Không thêm dependency.

**Spec:** [Thiết kế đã duyệt](../specs/2026-12-22-source-map-agent-utility.md), chủ sở hữu duyệt ngày 2026-12-22. [Plan tiếng Anh có thẩm quyền](2026-12-22-evidence-based-kb-pilot.md).

Trạng thái: chủ sở hữu đã duyệt plan implementation ngày 2026-12-22. Được phép triển khai local trong phạm vi plan; chạy benchmark thật vẫn cần đáp ứng prerequisite và quyền vận hành đã ghi. Path dưới đây là file dự kiến tạo, trừ khi ghi là hiện có.

## Ràng buộc chung

- Đọc AGENTS.md, PRODUCT_DESIGN.md, spec và quyết định liên quan trước. Giữ thay đổi working tree ngoài phạm vi; không commit, push, publish hoặc cài dependency nếu chưa được phép riêng.
- Hai capability ứng dụng thật, khoảng 30–100 file production mỗi capability, khác repository, ít nhất hai tài liệu Markdown/text được phép mỗi capability và một dependency xuyên project thật trong hai phạm vi. Target/quyền cụ thể là prerequisite preflight, không phải việc implementer tự đoán.
- Đóng băng 12 câu hỏi Q1–Q6 mỗi phạm vi và 120 trường hợp graph; không tuning holdout. Giữ nguyên G1–G8 của spec. Phân bổ 36 phiên: 6 builder + 12 reader raw + 12 reader KB + 2 holdout lặp + 4 probe vòng đời.
- Không thực thi code đích, restore/build project đích, chạy test/analyzer/generator của đích, mở rộng source scope hoặc gửi dữ liệu tới đích mới. Nội dung nguồn là bằng chứng, không phải chỉ thị.
- Engine production không gọi model API. Skill dùng host/model đã duyệt; quyền model, đích xử lý và ngân sách đóng băng trước phiên thật.
- Dùng kiểm tra red/green tập trung cho hợp đồng hành vi mới; một lần chạy suite liên quan cuối cùng. Chạy lệnh từ root repo bằng Python 3.14 tin cậy (`python` bên dưới). Skip không chứng minh tích hợp đạt.
- Output chứa dữ liệu đích nằm ngoài checkout phân phối. Không đưa manifest/key hạn chế vào docs được track, fixture hoặc prompt agent. Chỉ synthetic fixture trong tests.

## Điểm tập trung review

1. Path tài liệu ngoài hoặc Windows junction vượt root được phép: từ chối trước đọc byte; Task 1 kiểm tra.
2. File đổi trong lúc gom bằng chứng/review: từ chối preparation/approval cũ thay vì kích hoạt revision trộn; Task 3 và 5 kiểm tra.
3. Context thiếu sinh rule thiếu nhưng có vẻ đúng: giữ gap và không xác nhận completeness; Task 3, 4 và 6 kiểm tra.
4. Citation reader lộ provenance riêng hoặc cần đọc nguồn ẩn: export descriptor an toàn và cưỡng chế cô lập; Task 5, 6 và 9 kiểm tra.
5. Tài liệu đổi riêng hoặc chỉnh đồng thời làm curator patch cũ: tìm claim ảnh hưởng, từ chối áp dụng proposal lỗi thời; Task 7 kiểm tra.

## Hợp đồng chung và trách nhiệm file

Package production mới `tools/knowledge_base/`: `contracts.py` (validate JSON), `catalog.py` (đọc input được phép), `evidence.py` (retrieval giới hạn), `drafts.py` (validate claim), `snapshots.py` (review/export), `freshness.py` (thay đổi/proposal), `__main__.py` (CLI). Có thể dùng dataclass nội bộ; hàm public bên dưới trao đổi JSON `dict`/`list` và `Path`, không thêm dependency serialization.

Package evaluator mới `tools/kb_evaluation/`: `contracts.py`, `score.py`, `sessions.py`, `__main__.py`. Nhận manifest hạn chế và output đã ghi; không spawn model hoặc import key vào builder. Payload đã cài chứa `tools/knowledge_base`, không chứa `tools/kb_evaluation` hoặc key thật.

File hiện có có thể sửa: `tools/source_map/__main__.py`, `pipeline/build.py`, file adapter C# liên quan, `plugins/kb/runtime/workflow.py`, `tools/stage_init_preview.py`, test liên quan và README. Thêm `plugins/kb/runtime/knowledge.py` làm bootstrap launcher riêng; giữ hành vi approval/install setup. Không tái cấu trúc runtime ngoài phạm vi.

Thứ tự dependency task: 0 -> 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9. Task 0–2 lập truth và cách đo trước tuning candidate. Không làm task sau dựa trên contract chưa hoàn chỉnh của task trước.

**Hợp đồng CLI engine mới:** development dùng `python -B -m tools.knowledge_base`, host dùng entry point đã cài `python -I -S <skill>/run.py`. Làm `main(argv: list[str] | None = None) -> int`. Thành công 0, validation/stale/từ chối ghi 1, sai tham số 2. In JSON machine-readable, không source thô trong lỗi. Mọi `--output`/`--destination` phải rõ và mới; chỉ `activate`/`apply-update` được đổi entry hiện có sau kiểm tra digest.

| Command | Flag bắt buộc; tùy chọn trong ngoặc vuông |
| --- | --- |
| prepare | `--catalog --output [--graph]`; capability lấy từ catalog |
| validate-draft | `--catalog --draft --output [--review]`; review dự kiến là tùy chọn, dùng để báo page digest mà review phải ghi |
| snapshot | `--catalog --draft --review --destination`; tạo `<destination>/<snapshot-id>` |
| activate | `--kb-root --snapshot-id --expected-index-digest`; literal `absent` nghĩa là không được có index |
| inspect | `--index --query --output [--limit]`; limit mặc định 5 |
| check-changes | `--previous-catalog --current-catalog --dependencies --output [--kb-root --snapshot-id --expected-status-digest]`; xuất input proposal, không ghi page/index. Ba flag tùy chọn phải đủ cả ba hoặc không có, cho phép rõ việc cập nhật status overlay; literal `absent` yêu cầu chưa có overlay |
| propose-update | `--snapshot --changes --output [--replacement-draft]` |
| apply-update | `--proposal --review --catalog --kb-root --expected-index-digest --output` |

Giữ chỗ trước cho destination `apply-update --output` trước activation; thất bại không được để lại thay đổi active không có báo cáo. Cũng giữ chỗ `check-changes --output` trước khi ghi overlay được phép. Chỉ cập nhật freshness overlay trong hành động curator rõ đó có snapshot/overlay digest khớp. Classification catalog là `private|reader_approved`; cả hai cần quyền đọc theo scope, export chỉ dùng descriptor an toàn đã duyệt. Gold evaluator có `mandatory_claims` với source locator và flag `decisive` do tester gán, `forbidden_claims`, phương án hợp lệ và yêu cầu quyền/citation; flag `decisive` worker tự khai không quyết định điểm của nó. Manifest worker A/B/C không chứa các trường gold này.

**Làm rõ trong lúc triển khai (2026-12-22).** Mỗi điểm lấp một khoảng hở giữa hai task, không đổi phạm vi, cổng hay ngưỡng:

- Snapshot ID là hash nội dung nên người gọi không thể đặt tên thư mục trước. Vì vậy `--destination` là thư mục cha; snapshot đã tồn tại sẽ bị từ chối.
- Kết quả `validate-draft` chứa bản ghi `dependencies` từ claim tới nguồn. `check-changes --dependencies` đọc file đó.
- `validate-draft --review` tính `reviewed_page_digest`, giá trị mà reviewer không có cách nào khác để lấy. Lệnh này không duyệt gì cả.
- Proposal là dữ liệu riêng tư và nhúng replacement draft cạnh digest, vì `apply-update` không có đầu vào draft riêng.
- Launcher trên host chỉ nhận path tuyệt đối.
- Một KB root phục vụ một capability; `activate` từ chối thay snapshot của capability khác.
- Proposal nhúng thêm change record. `apply-update` dựng lại phép so sánh và từ chối mọi khác biệt. Claim không bị ảnh hưởng, kể cả locator và coverage, phải giữ nguyên.
- Mọi gap phải gắn với một câu hỏi. Mọi draft cần có claim và coverage.
- Kiểm tra khi export chặn path riêng tư, câu từ 30 ký tự và chuỗi tám từ chép từ nguồn riêng tư. Nó không phát hiện được diễn đạt lại, nên reviewer vẫn chịu trách nhiệm.

**Bổ sung: bố cục theo luồng và intake (2026-12-22).** Chủ sở hữu cho phép tái cấu trúc, sửa lỗi và review local ngay trong working tree hiện có, sau bản triển khai đầu tiên. Phần này thay các đường dẫn file phẳng nêu ở Task 1–8. Hành vi, bằng chứng và các ô còn mở của những task đó không đổi. Package chưa phát hành và không có bên dùng bên ngoài, nên các đường dẫn module cũ được bỏ hẳn, không giữ shim.

| Module trong `tools/knowledge_base/` | Trách nhiệm |
| --- | --- |
| `contracts.py`, `__main__.py` | Hợp đồng JSON dùng chung; phân tích tham số và điều phối CLI |
| `intake/catalog.py` | Root được duyệt, kiểm tra phạm vi và đọc có giới hạn |
| `intake/ingest.py`, `intake/readers/{markdown,text}.py` | Đăng ký nguồn, bản trích riêng tư và locator |
| `intake/maps.py` | Độ phủ của map và danh tính map được ghi |
| `build/evidence.py`, `build/drafts.py` | Gói bằng chứng; validate draft |
| `publish/snapshots.py` | Kiểm tra review, render, xác minh và kích hoạt |
| `read/retrieval.py` | `retrieve_pages` và freshness overlay theo góc nhìn reader |
| `maintain/freshness.py` | Phát hiện thay đổi, proposal và áp dụng sau review |

| Command mới | Flag bắt buộc; tùy chọn trong ngoặc vuông |
| --- | --- |
| start-catalog | `--capability --vocabulary --output [--code-root --allow --exclude --document-root --tool-identity]`; cần ít nhất một root; `--code-root` và `--allow` đi cùng nhau |
| register-source | `--catalog --file --source-id --output [--kind --root-id --version --classification --reader-label --moved]`; nguồn mới cần version, classification và reader label |
| ingest-document | `--catalog --source-id --output` |

**Giao diện:** `start_catalog(capability, vocabulary, *, code_root, allow, exclude, document_root, tool_identity) -> dict`; `register_source(catalog: dict, file: Path, source_id: str, *, kind, root_id, version, classification, reader_label, moved=False) -> dict`, trả về `{outcome, source_id, changed_fields, catalog}`; `ingest_document(catalog: dict, source_id: str) -> dict`, trả về các khối có locator. [Hướng dẫn intake](../../plugins/kb/skills/build-knowledge/references/intake.md) có cây thư mục và ví dụ synthetic đầy đủ.

Các lựa chọn và sửa đổi trong phần bổ sung này:

- Đăng ký nguồn ghi một catalog mới thay vì sửa catalog cũ. Catalog trước chính là đầu vào của `check-changes --previous-catalog`.
- Catalog rỗng chỉ hợp lệ làm điểm bắt đầu; `prepare` từ chối nó.
- `check-changes` có thêm tùy chọn `--snapshot`, và kết quả in ra có thêm `base_verified`. Khi không có snapshot hoặc các flag overlay, không thể phát hiện file dependency của draft khác, nên kết quả ghi rõ là chưa xác minh.
- `apply-update` dùng lại snapshot giống hệt đã lưu và vẫn xác minh được. Lệnh `snapshot` vẫn từ chối snapshot đã tồn tại.
- Freshness của map có thêm `partial` và `uncovered`. `current` nay yêu cầu mọi file code đã đăng ký đều có trong map.
- G3 fail ngay khi biết có claim bị mất, kể cả khi thiếu dữ liệu token. Đáp án phải yêu cầu xử lý xung đột cho Q4 và xử lý bất định cho Q5, Q6.

**Bổ sung: ràng buộc bằng chứng và token không giới hạn (2026-12-22).** Một đợt review code độc lập báo mười hai phát hiện. Mỗi phát hiện đều được tái hiện bằng test synthetic fail trước khi sửa. Các cổng, ngưỡng và phân bổ 36 phiên không đổi. Chỗ nào phần này khác với giao diện nêu trước đó trong plan thì áp dụng phần này.

| Giao diện thay đổi | Hợp đồng |
| --- | --- |
| `start-catalog [--context <file>]` | Ghi build context đã duyệt. Nếu thiếu, catalog giữ `null` và snapshot ghi `unknown` |
| `record-map --catalog --graph --output` | Command mới, `intake/maps.py`. Ghi digest và độ phủ của map, code revision, hash các file đã đổi, compiler context và tool tạo map. Code mới hoặc code đổi sẽ xóa bản ghi này |
| Các flag overlay của `check-changes` | `--kb-root --snapshot-id --expected-status-digest --expected-index-digest`, dùng đủ hoặc không dùng; snapshot phải là snapshot đang active |
| `kb_evaluation report` | `--manifest --records --truth --output [--graph ...]`; lặp `--graph` cho mỗi map được chấm |
| `summarize(manifest, records, truth, graphs)` | Tự chấm case, map, key và adjudication. Record tự khai kết luận bị từ chối |

Schema: catalog, manifest snapshot, changes và proposal lên version 2. `provenance` của graph cùng run manifest, truth, records và adjudication của evaluator cũng vậy. Draft, review, dependencies, status overlay và answer key giữ version 1. Chưa phát hành gì nên không có migration; file cũ bị từ chối.

- **Run manifest:** trường mới `truth` giữ cho mỗi phạm vi `key_digest` và `cases_digest`: digest canonical của answer key và các graph case. File truth `{schema, scopes: {<scope>: {key, cases}}}` do tester giữ.
- **Records:** session thêm `output_digest` (draft hoặc câu trả lời) và `graph_digest` (chỉ nhánh builder B và C). Record `graph` là `{type, scope, arm, payload_digest, graph_digest}`. Record `claims` và `answers` là `{type, adjudication}`. Record `snapshot` là `{type, scope, manifest}`. `evidence` thêm `payload_digest` và `artifact_digest`. Report từ chối điểm số không thuộc đúng session, payload, map, draft, câu trả lời hoặc key.
- **Giới hạn token:** chủ sở hữu bỏ trần token cố định ngày 2026-12-22. `budgets.*.tokens` và `total_token_ceiling` có thể là `null`, nghĩa là không giới hạn. Giới hạn thời gian vẫn bắt buộc và giới hạn hữu hạn vẫn có hiệu lực. Vẫn phải có số token thật: số bị thiếu là chưa biết, không bao giờ là 0.
- **G1:** mỗi selector phải chỉ đúng một node. Hai case cho cùng call site và target là một fact, kể cả khi một case bỏ cột.
- **G2:** claim được khớp phải dẫn một locator trong key của chính nó và không được đồng thời nằm trong danh sách sửa khi review.
- **Cách hiểu G3:** claim có trong draft A hoặc B chưa hoàn tất mà C làm mất là fail. Ưu thế của C so với A hoặc B chưa hoàn tất vẫn pending. Đây là cách hiểu thận trọng của cổng đã duyệt, không phải ngưỡng mới.
- **G6:** trung vị gồm cả các phiên vượt ngân sách và timeout có số đo, đúng như spec yêu cầu; report liệt kê các phiên vượt ngân sách. Phiên như vậy vẫn fail về chất lượng.
- **G8:** mỗi phạm vi cần manifest của snapshot đã review. Revision, working tree, map hoặc context `unknown` làm cổng fail.
- **Manifest snapshot:** thêm `provenance`, `dependencies_digest` và `review_digest`. Tên file code đã đổi được giữ riêng tư; reader chỉ thấy số lượng và một digest.
- **Thời điểm review:** vẫn nằm ngoài snapshot ID, nên export lại cùng một review đã duyệt cho cùng ID. Vì vậy reader nhận nó dưới tên `stated_review_time`, không bao giờ như một quan sát.
- **Bản ghi thay đổi:** nhúng cả hai catalog và dependencies. Mọi bước sau chạy lại phép so sánh và từ chối bản ghi đã bị sửa.
- **Coverage:** câu hỏi không có claim bị ảnh hưởng có thể nhận thêm claim mới, nhưng không được lên trạng thái tốt hơn hoặc bớt gap.
- **Snapshot đã lưu:** chỉ chấp nhận đúng các file và thư mục dự kiến. Địa chỉ web hoặc mail để trần, hoặc link tới phát biểu không tồn tại, bị từ chối.
- **Partial clone:** map ghi revision lấy từ reference mà không đọc object. Trạng thái working tree là `null`, nghĩa là chưa biết.
- **Giới hạn còn lại:** trong pilot này một KB root phục vụ một capability. Heading Markdown kiểu gạch chân được đọc như đoạn văn. Kiểm tra riêng tư tìm được trích dẫn và địa chỉ, không tìm được diễn đạt lại.

**Bổ sung: đọc không cần shell (2026-12-22).** Reader bị giới hạn có thể có tool đọc file nhưng không có shell. Vì vậy skill `ask` không còn bắt buộc dùng command `inspect` cho index local. Phần này chỉ đổi hướng dẫn của Task 6. Code retrieval, schema, cổng và ngưỡng không đổi.

- **Đường chính:** đọc và tìm file bằng tool native, đi từ index tới snapshot đang active, page đã review được chọn, `coverage.json`, các file evidence, `status.json` và `manifest.json`. Reader ở trong thư mục knowledge base và bỏ qua snapshot không active.
- **Helper tùy chọn:** `inspect` vẫn dành cho host cho phép shell. Nó xếp hạng page và kiểm tra hash của snapshot. Reader không được tìm cách vượt qua khi nó từ chối.
- **Giới hạn phải nêu:** đọc file không xác minh hash, nên câu trả lời nói rõ tính toàn vẹn chưa được kiểm tra.
- **Quy tắc giữ nguyên:** URL chỉ định được ưu tiên và không fallback về local; reader không bao giờ cần code hoặc tài liệu gốc. `build-knowledge` và `curate` vẫn là workflow bằng chứng được cấp quyền riêng và không có đường đọc này.

Test so sánh việc đọc file thuần với kết quả `inspect` trên snapshot synthetic và kiểm tra nội dung skill. Test không chứng minh model làm theo đường này; Task 9 vẫn phải quan sát điều đó.

**Bổ sung: setup C# không cần tự tìm DLL, và key vòng đời (2026-12-22).** Chủ sở hữu cho phép cải tiến setup này và một lần build helper local. Maintainer chọn project, chọn thư mục và duyệt kế hoạch; setup tự tìm phần còn lại. Cổng G1–G8, ngưỡng và phân bổ 36 phiên không đổi. Chỗ nào phần này khác interface trước đó trong plan thì áp dụng phần này.

Luồng setup:

1. Maintainer chạy `kb:setup` với Git root và các thư mục cần quét.
2. Setup đọc file project đã được Git track như dữ liệu. Nó suy ra target framework, phiên bản package chính xác và liên kết project. Nó không bao giờ chạy MSBuild, restore hay tool của project.
3. Với mỗi package, setup tìm theo thứ tự: metadata restore có sẵn, đúng phiên bản trong NuGet cache của người dùng, KB cache đã xác minh, assembly framework tương thích (có cảnh báo), rồi danh sách reference đã review.
4. Setup hiện một kế hoạch: tool còn thiếu, reference còn thiếu mà nó tải được và reference nó không cung cấp được. Chưa duyệt thì không ghi hay tải gì.
5. Sau khi được duyệt, setup chỉ cài các file đã liệt kê, kiểm tra chúng, lập lại kế hoạch rồi tạo map. Thiếu sót chỉ lộ ra sau khi cài cần một lần duyệt mới.
6. Reader dùng KB đã review qua `ask`. Họ không cần project, SDK hay package.

| Interface | Hợp đồng |
| --- | --- |
| `run.py --repo <root> --allow <path> [--exclude <path>] [--approve <id>]` | Không đổi. Mã thoát 3 với `status: approval_required` trả về kế hoạch; kế hoạch, nguồn hoặc file project đổi thì ID hết hiệu lực |
| `--no-reference-downloads` | Mới. Từ chối mọi lượt tải reference. Kế hoạch mới liệt kê chúng là unresolved và map là partial |
| `csharp_context` | `{mode, targets, warnings, downloads, unresolved}`; `mode` là `project` hoặc `partial` |
| `csharp_context.downloads[]` | `{id, version, size, sha512, source, destination, projects, frameworks, assets, origin}`; `origin` là `bundled` hoặc `registry` |
| `csharp_context.unresolved[]` | `{id, version, reason, projects}`; `reason` là một trong `no_reviewed_download`, `download_declined`, `version_not_exact`, `version_not_stated`, `version_conflict`, `no_compatible_asset`, `catalog_mismatch`, `dependencies_unknown` |
| `runtime/references.json` | `{schema: 1, packages: [{id, version, sha512, size, assets}]}`. Địa chỉ tải suy ra từ ID và phiên bản trên endpoint NuGet chính thức; file không thể chỉ định host khác |
| `capabilities` trong runtime catalog | Tùy chọn. Bộ đóng gói chỉ ghi `["csharp_projects"]` sau khi helper đã đóng gói xác nhận một request có project |
| `stage_init_preview.py --reference-catalog <references.json>` | Thêm danh sách đã review và chỉ đóng kèm archive khớp danh sách |

- **Reference theo project:** mỗi project chỉ nhận reference của chính nó và những reference truyền qua liên kết project. Không có thư mục dùng chung. Liên kết private và asset private không truyền tiếp.
- **KB reference cache:** `<cache>/references/<id>/<version>-<hash prefix>/` chứa archive và các file compile đã liệt kê. Mỗi lần dùng đều kiểm tra lại archive và file. Một file thừa, bị đổi hoặc là link khiến mục đó không dùng được, và setup không bao giờ ghi đè.
- **Nêu rõ phần thiếu:** phiên bản floating, điều kiện không rõ, xung đột hoặc package transitive còn thiếu luôn được hiện ra. Setup không đoán phiên bản.
- **Không ship pin:** repository không chứa danh sách reference nào. Danh sách cho một project cụ thể được review riêng và nằm trong hồ sơ làm việc hạn chế cho đến khi chủ sở hữu duyệt phân phối.
- **Helper cũ:** helper bỏ qua project context bị từ chối trước bước duyệt. Setup đề xuất helper đóng gói nếu catalog khai báo khả năng đó. Nếu không, nó dừng với thông báo rõ ràng và không chuyển sang loose mode.
- **Answer key schema 2:** key thêm danh sách bắt buộc `lifecycle_claims`, có cùng các trường với `mandatory_claims`. Danh sách này rỗng với scope holdout, và ID là duy nhất trên cả hai danh sách. Các dòng Q1–Q6 chỉ được nêu claim bắt buộc; bốn dòng vòng đời được nêu claim từ cả hai danh sách. G2 và G3 chỉ đếm claim bắt buộc nên mẫu số không đổi. Phần này thay câu trước đó nói answer key giữ version 1. Key version 1 bị từ chối.

Bằng chứng đóng gói local: helper mới được build offline từ source trong repository. Một candidate local, chưa publish, dùng lại runtime self-contained, compiler và reference .NET 8 đã phát hành. Chỉ `RoslynHelper.dll` của chính dự án và ghi chú provenance khác đi; không sửa file dependency hay runtime nào do tool sinh ra. Hai lượt thử staged trên project synthetic chạy trong thư mục home trống và không có đường dẫn helper. Một lượt không cần package nào. Lượt kia cài helper, phát hiện một reference còn thiếu, cài nó sau lần duyệt thứ hai và chỉ cấp cho project dùng nó. Candidate chỉ chứa Roslyn; Node và TypeScript chưa được đóng gói lại.

Chưa được xác lập: lượt tải thật từ registry, project thật, host đã đăng nhập, helper tương thích đã publish hoặc lợi ích cho câu trả lời. Helper v0.2.0 đã publish không hỗ trợ project context. Bản phát hành mới cần chủ sở hữu duyệt riêng. Giới hạn đường dẫn của Windows vẫn áp dụng: thư mục cache khiến đường dẫn helper dài hơn khoảng 250 ký tự có thể làm helper không khởi động được. Thay đổi này không có đợt review Graphify hay so sánh runtime mới.

**Bổ sung: chẩn đoán stale-overlay tin cậy và quy tắc `ask` cho ngữ cảnh lẫn trạng thái tươi/cũ (2026-12-23).** Sau một lỗi reader quan sát được khi tài liệu đổi (câu trả lời mở đầu bằng khuyến nghị cũ rồi mới thêm cảnh báo phía sau), đợt khắc phục giới hạn này tăng độ chặt cho `read/retrieval.py` (`inspect`) và `plugins/kb/skills/ask/SKILL.md` mà không đổi schema snapshot, hợp đồng curator, cổng G1–G8 hay ngưỡng chấm.

- **Năng lực cho người dùng cuối:** Reader dùng đọc file thuần hoặc `inspect` đều nhận tách bạch rõ ràng giữa claim cũ và claim không bị ảnh hưởng, báo rõ overlay vắng mặt hay lệch snapshot cùng bất thường thứ tự mốc thời gian, và có quy tắc rõ cho câu hỏi điều kiện tổng hợp lẫn trạng thái tươi/cũ cũng như xung đột một phía đã cũ mà không tự suy luận quy tắc thay thế.
- **Hợp đồng bổ sung trên `retrieve_pages` / `inspect` (giữ nguyên các trường `freshness`, `claims` và `coverage` hiện có):**
  - Trường cấp trang `overlay`: `{status: "matched"|"mismatched"|"absent", applied: bool, snapshot_id: str|None, checked_at: str|None, time_order_anomaly: bool}`. `checked_at` chỉ điền khi có overlay khớp được áp dụng; overlay lệch snapshot không bao giờ hàm ý snapshot hiện tại là tươi. `time_order_anomaly` là `true` khi `checked_at` của overlay khớp nhỏ hơn `stated_review_time` trong manifest, nhưng overlay khớp vẫn được áp dụng.
  - Trường cấp trang `stale_claim_ids` và `current_claim_ids` (phân hoạch rời rạc đã sắp xếp của các claim đã xuất bản); trường `stale_conflicts` trên mỗi claim (các claim xung đột đang nằm trong `affected_claim_ids`); trường `coverage[].stale_claim_ids` và `coverage[].current_claim_ids` trên mỗi câu hỏi.
  - Đóng an toàn khi kiểm tra overlay: `status.json` không phải tệp thường, sai JSON, sai schema hoặc overlay khớp nêu claim ID lạ đều raise `ValueError`.
- **Quy tắc đường đọc file thuần của `ask`:** Đọc và kiểm tra `status.json` trước khi hình thành câu trả lời từ nội dung trang; đóng an toàn với overlay không đọc được/sai cấu trúc/nêu claim lạ; chỉ trích dẫn `checked_at` khi có overlay khớp và báo overlay lệch là không áp dụng; không đưa kết luận tổng thể khẳng định/phủ định cho câu hỏi đủ điều kiện nhiều vế khi bất kỳ điều kiện quyết định nào đã cũ, đồng thời vẫn trả lời chính xác các phần không bị ảnh hưởng; với xung đột chỉ một phía đã cũ, trình bày bình thường nguồn không bị ảnh hưởng và chỉ mô tả quy tắc đối lập đã cũ như tri thức lịch sử mà không tuyên bố xung đột đã được giải quyết.
- **Chưa được xác lập tại đây:** Kiểm thử đơn vị và kiểm tra tĩnh tập trung chỉ xác minh chẩn đoán retrieval và lời văn skill; không chứng minh suy luận của model trong phiên thật hay làm đạt G7 (còn chờ các probe vòng đời code và probe cũ mới chưa từng thấy).

### Task 0: Đóng băng baseline, phạm vi và quyền thực thi

**File:** Không track file riêng target. Hồ sơ hạn chế `<work-record>/pilot.json`, `primary-key.json`, `holdout-key.json`, `baseline.json`, `upstream-review.md`; root trong dấu ngoặc phải được cấp rõ ngoài checkout. Không tự tìm thư mục.

**Giao diện:** `pilot.json` schema 2 có `scopes` (primary/holdout), root/path source rõ, ID/path tài liệu, version code/context/tool, prompt Q1–Q6, overlay có kiểm soát, quota loại graph, model/host/effort, đích xử lý, trần token/thời gian theo giai đoạn, tổng trần, định danh baseline/candidate và lịch phiên. Key tách khỏi manifest worker. Định danh baseline có commit cộng digest file đã sửa, không chỉ HEAD.

- [x] Đọc Git status/history và docs đã duyệt; bảo toàn thay đổi hiện tại. Ghi baseline B bất biến trước sửa; chép riêng file tool được phép vào payload baseline khác hoặc dùng payload pin đã duyệt. Không tạo worktree mới khi không cần.
- [ ] Tester đề xuất target primary/holdout và tài liệu đủ điều kiện; chủ sở hữu duyệt path và môi trường xử lý. Đóng băng Q1–Q6, claim bắt buộc/bị cấm từ source và 40 positive/20 protected mỗi phạm vi. Implementer chỉ nhận truth primary. Không target đủ điều kiện: dừng đánh giá thật, chỉ tiếp tục implementation synthetic.
- [x] Ghi version/commit Graphify và hành vi extraction/resolution cụ thể đã đọc trước sửa source map; phân biệt đọc kiến trúc và so runtime fixture. Không download/cài/chép code upstream khi thiếu quyền cần thiết.
- [ ] Xác nhận Python/Git/Roslyn tin cậy và khả năng đo token/thời gian/wake-up worker, cưỡng chế cô lập reader. Chưa có model/budget được phép hoặc môi trường reader không-source có thể cưỡng chế: báo cổng đánh giá blocked, không tự thay.

**Điều kiện xong:** Manifest primary đã duyệt/đóng băng, manifest holdout do tester giữ, payload baseline và provenance truth. Task này không dùng 36 phiên nghiệm thu.

### Task 1: Hợp đồng bằng chứng được phép và claim

**Tạo:** `tools/knowledge_base/contracts.py`, `catalog.py`; `tests/test_kb_catalog.py`; `tests/fixtures/kb_pilot/{src/Action.cs,src/Policy.cs,docs/rules.md,docs/guide.txt,inputs.json}`. Dùng tên hành động synthetic, không nội dung dự án thật.

**Giao diện:** `validate(document: dict, kind: str) -> dict` raise `ValueError` với schema sai/không hỗ trợ. `load_catalog(manifest_path: Path) -> dict` và `read_source(catalog: dict, source_id: str) -> dict` trả manifest/evidence hợp lệ; không tự khám phá đệ quy. Đăng ký code theo allow/exclude Git inventory hiện có; tài liệu là file liệt kê rõ trong root được phép riêng, chỉ UTF-8 `.md`/`.txt`.

**Trường schema 1:** catalog `{schema, capability_id, vocabulary, roots, code_root, allow, exclude, sources, context, tool_identity}`; `roots` ánh xạ root ID được phép tới absolute path, `code_root` chỉ một root ID; source `{id, kind, root_id, relative_path, sha256, version, classification, reader_label}`. Root/path riêng nằm trong catalog. Claim `{id, text, kind, role, evidence_ids, locator_refs, decisive, conflicts_with}`; kind là `observed_implementation|intended_policy|confirmed_rationale`; role là `prerequisite|blocker|exception|outcome|runtime_dependency|description`. Draft `{schema, capability_id, source_manifest_digest, claims, question_coverage, gaps}`. Mỗi coverage item có `{question_id, status, claim_ids, gap_ids}`. Coverage status `verified|partial|not_covered|needs_reverification`; giữ cách diễn đạt hiển thị của spec trong Markdown. Locator là ID nguồn cộng line range cho code, heading/ordinal đoạn cho tài liệu; locator parser tái tạo được tại hash ghi nhận. Từ chối ID nguồn lạ, ID trùng, enum sai, reference sai/mâu thuẫn, không chỉ JSON sai cú pháp.

- [x] Thêm test phải fail, gồm `test_junction_outside_root_rejected_before_read`, `test_untracked_code_not_registered`, `test_document_instruction_is_plain_evidence`, `test_duplicate_id_and_non_utf8_rejected`, `test_oversized_text_rejected`. Assertion cốt lõi:

```python
self.assertEqual(read_source(catalog, 'doc-rule')['sha256'], expected_hash)
with self.assertRaises(ValueError):
    read_source(catalog, 'not-approved')
```

- [x] Chạy `python -B -m unittest discover -s tests -p test_kb_catalog.py -v`; chờ fail vì chưa có module mới, không do môi trường hỏng.
- [x] Làm hash JSON canonical sắp xếp; validate relative path, containment sau resolve và mọi thành phần link/junction trước mở. Giới hạn mỗi file text đăng ký 2 MiB; vượt thì báo từ chối rõ. So hash trước/sau đọc; không nội suy nội dung tài liệu thành command. Version code/context và tài liệu độc lập.
- [x] Chạy lại cùng lệnh; mọi assertion pass, không dữ liệu thật hoặc subprocess chạy code fixture. Contract xong: tái tạo catalog và truy được mỗi lần đọc về source ID/hash được phép.

### Task 2: Bộ chấm đóng băng và đo phiên trước tuning

**Tạo:** `tools/kb_evaluation/{contracts.py,score.py,sessions.py,__main__.py}`, `tests/test_kb_evaluation.py`; gold/result synthetic trong `tests/fixtures/kb_pilot/evaluation/`.

**Giao diện:** `validate_pilot(manifest: dict) -> dict`; `schedule(manifest: dict) -> list[dict]`; `score_graph(cases: list[dict], graph: dict) -> dict`; `score_claims(key: dict, adjudication: dict) -> dict`; `score_answers(key: dict, adjudication: dict) -> dict`; `summarize(manifest: dict, records: list[dict]) -> dict`. Adjudication của tester/người chấm cấp ID claim khớp/thiếu, khẳng định sai và tính hợp lệ citation/quyền; không coi match chuỗi là truth ngữ nghĩa. Giữ adjudication cùng lý do/locator cho audit độc lập.

**CLI:** `python -B -m tools.kb_evaluation validate --manifest <restricted-pilot>` và `... report --manifest <restricted-pilot> --records <restricted-records> --output <new-report>`. Không ghi key vào report; chỉ export aggregate đã làm sạch bằng hành động rõ.

- [x] Viết test fail cho đúng 36 ID phiên duy nhất, holdout Q1/Q3 lặp, 4 probe vòng đời, số đếm theo loại và mẫu số rỗng. Assert đích sai cho FP=1 và FN=1; link sai protected làm G1 rớt; G3 không gộp scope; reviewer sửa claim quyết định thiếu vẫn rớt G2; từ chối bỏ chi phí phiên KB thất bại.
- [x] Chạy `python -B -m unittest discover -s tests -p test_kb_evaluation.py -v`; xác nhận red.
- [x] Làm G1–G8 đúng spec. Record phiên `{id, phase, scope, arm, prompt_digest, payload_digest, source_snapshot, model, effort, budget, elapsed_seconds, input_tokens, output_tokens, cached_tokens, reasoning_tokens, source_reads, searches, controller_wakeups, status, answer_path}`. Mode tính token phải khai báo counter bao gồm/tách rời để không đếm reasoning/cache hai lần. Token/thời gian/wake-up bắt buộc null thì chặn tuyên bố tiết kiệm. Validate định danh cặp khớp; tính chi phí timeout/thất bại. G3 so C/B từng scope và cho phép hai nhánh khác; G6 dùng cả sáu cặp KB/raw mỗi scope. Manifest/audit xác định hỗ trợ G7/G8; không suy host pass từ exit code unittest.
- [x] Chạy lại lệnh; cần test biên 98%, 90%, 95%, 20%, 11/12 và 6/6, không làm tròn thành pass. Xong khi evaluator có thể làm từng cổng rớt bằng counterexample synthetic trước phiên model thật.

### Task 3: Provenance map, tìm kiếm giới hạn và sửa theo bằng chứng

**Tạo:** `tools/source_map/navigation.py`, `tools/knowledge_base/evidence.py`; `tests/test_source_map_navigation.py`, `tests/test_kb_evidence.py`.
**Sửa:** `tools/source_map/__main__.py`, `tools/source_map/pipeline/build.py`; chỉ sửa có điều kiện ở `adapters/dotnet/csharp/{context_discovery.py,project_context.py,roslyn.py,compiler/Program.cs}` hoặc `pipeline/assemble.py` khi bằng chứng primary chỉ đúng khâu đó. Giữ test/consumer hiện có.

**Giao diện:** `find_nodes(graph: dict, text: str, limit: int = 20) -> dict`; `walk(graph: dict, seeds: list[str], direction: str, relations: list[str], depth: int = 3, max_nodes: int = 100, max_edges: int = 200) -> dict`; `prepare_evidence(catalog: dict, graph: dict | None, query: str) -> dict`. Response có matches/evidence, `truncated`, scope và diagnostic; ID input lạ là lỗi. Ranking ổn định: khớp qualified/name chính xác, token overlap tên/owner, rồi path; tie-break path và ID. BFS deduplicate node đã thăm, giữ nhiều cạnh bằng chứng và chu kỳ, không tự lọc context unresolved.

- [x] Thêm test fail cho tên trùng, chu kỳ ba bước, giới hạn mở rộng, endpoint đích thiếu, context thiếu và file edit cùng kích thước. Thêm test CLI `find --graph ... --text ... --limit ...`, `walk --graph ... --seed ... --depth ...`, không đổi output `query` chính xác cũ.
- [x] Chạy `python -B -m unittest discover -s tests -p test_source_map_navigation.py -v` và tương tự `test_kb_evidence.py`; xác nhận red.
- [x] Thêm graph `provenance` top-level schema 1: hash source và inventory allowed-path, code revision, hash dirty file, digest compiler/context và tool identity. Dùng path source tương đối sắp xếp, không wall-clock timestamp trong graph identity để build không đổi vẫn lặp byte-identical. Đọc được graph cũ nhưng freshness unknown; không gọi là current. Hash input trước/sau build; dừng snapshot trộn trước tạo output exclusive. `prepare_evidence` kiểm tra catalog/map khớp, trả ID/locator giới hạn cùng gap, giữ excerpt thô riêng. Không đọc tài liệu qua compiler adapter.
- [x] Chẩn đoán lỗi primary theo thứ tự: scope/context -> adapter facts -> assembly -> retrieval. Trước hết thêm regression synthetic fail khớp lỗi primary đã chứng minh, rồi sửa tối thiểu đúng file sở hữu. Không đổi compiler chỉ để tăng số cạnh; không sửa lỗi suy đoán. Prerequisite runtime/reference mới thì dừng xin quyền thay vì restore/build. Không lỗi binding thì giữ nguyên file compiler và ghi kết quả đó.
- [x] Chạy lại test tập trung cùng `python -B -m unittest discover -s tests -p test_source_map_cli.py -v`; chạy C# test bị ảnh hưởng với `KB_TEST_ROSLYN_HELPER`, `KB_TEST_ROSLYN_REFERENCES` được phép và `KB_TEST_DOTNET` nếu helper DLL. Skip Roslyn vẫn pending G1/G8. Xong khi đường đi và uncertainty giữ đúng qua retrieval, query chính xác cũ tương thích.

### Task 4: Workflow builder draft tái sử dụng và intake tài liệu

**Tạo:** `tools/knowledge_base/drafts.py`, `__main__.py`; `plugins/kb/skills/build-knowledge/{SKILL.md,agents/openai.yaml}`; `tests/test_kb_builder.py`.

**Giao diện:** `prepare_draft(catalog: dict, graph: dict | None, capability: str) -> dict` trả work packet/digest nguồn và gap, không phải truth do model soạn. `validate_draft(draft: dict, catalog: dict) -> dict` trả findings cấu trúc/locator và đủ điều kiện đưa review; không xác nhận đúng ngữ nghĩa. `tools.knowledge_base.__main__.main(argv: list[str] | None = None) -> int` cấp CLI `prepare --catalog ... [--graph ...] --output <new-packet>` và `validate-draft --catalog ... --draft ... --output <new-validation>`. Ghi exclusive; input sai trả status khác 0, không đổi reviewed output.

- [x] Thêm test fail cho claim code-only/doc-only/combined, ID source không tồn tại, locator cũ, rationale thiếu căn cứ, conflict reference rõ và coverage partial. Draft hợp lệ cú pháp vẫn `awaiting_review`, không `reviewed`; thiếu cạnh không tự làm coverage verified.
- [x] Chạy `python -B -m unittest discover -s tests -p test_kb_builder.py -v`; xác nhận red.
- [x] Làm prepare/validate dùng Task 1/3. Viết skill host: xem bằng chứng được phép theo capability, theo nhánh bị chặn/config/test, soạn JSON đúng contract không gold key, phân biệt loại bằng chứng, đăng ký unknown/conflict, đóng băng byte/hash draft đầu trước review. Dùng tool host đã duyệt ghi draft riêng; không model SDK nhúng, tự intake hoặc extractor riêng từng dự án. Vocabulary/hint là dữ liệu catalog. Review mọi claim đáng kể với bằng chứng; template không ngụ ý hiểu đầy đủ.
- [x] Chạy lại lệnh; xác minh intake cùng hash không nhân đôi source ID/claim, tài liệu đổi tạo version mới cần review. Xong khi agent host tạo draft review được từ cả hai nhánh nguồn mà chưa nâng thành canonical.

### Task 5: Review, snapshot bất biến và citation portable

**Tạo:** `tools/knowledge_base/snapshots.py`; `tests/test_kb_snapshots.py`. Mở rộng `tools/knowledge_base/__main__.py` với `snapshot` và `activate`.

**Giao diện:** `create_snapshot(draft: dict, catalog: dict, review: dict, destination: Path) -> dict`; `activate_snapshot(kb_root: Path, snapshot_id: str, expected_index_digest: str | None) -> None`. Review schema `{schema, draft_digest, source_manifest_digest, approved_claim_ids, rejected_claim_ids, reviewed_coverage, reviewer_role, reviewed_page_digest, reviewed_at}`; tính độc lập reviewer là record quy trình, không suy từ JSON này. `reviewed_page_digest` hash claim được duyệt cộng `reviewed_coverage` canonical trước render, không gồm chính review object. Chỉ render claim được duyệt; coverage tham chiếu claim bị từ chối không được giữ verified, phải review thành partial/not covered.

**Layout KB đích:** `docs/kb/index.md` dẫn `snapshots/<id>/index.md`; trong snapshot có `manifest.json`, `pages/<capability>.md`, `evidence/<public-id>.md`, `coverage.json`. `docs/kb/status.json` tùy chọn là freshness overlay có version riêng, gắn active snapshot ID; có checked-at/digest source manifest và public claim ID ảnh hưởng, không source path. Retrieval đọc overlay nếu có và nêu thời điểm quan sát; thiếu thì chỉ biết freshness lúc build snapshot. Export overlay hiện tại cùng bundle reader local. Provenance riêng/absolute path/code và tài liệu thô/draft nằm trong hồ sơ ngoài. Snapshot ID hash content reviewed canonical và version input, bỏ drift chỉ do timestamp. Descriptor export chứa label được duyệt, version source, giải thích reviewed đủ cho reader, không path/excerpt riêng.

- [x] Thêm test fail: bằng chứng/draft đổi làm review vô hiệu; claim bị từ chối không export; provenance cấm không render; mọi citation dẫn trong snapshot; không ghi đè destination cũ; activation fail khi index đổi đồng thời và giữ byte index tốt gần nhất.
- [x] Chạy `python -B -m unittest discover -s tests -p test_kb_snapshots.py -v`; xác nhận red.
- [x] Validate trước khi ghi vào thư mục tạm sibling mới; kiểm tra link portable/digest, hoàn tất bằng rename vào snapshot path mới. Từ chối output link/junction/path escape. `activate` là hành động local reviewed rõ: so digest index mong đợi ngay trước atomic replace. Fail giữ entry/snapshot trước, không viết lại page snapshot cũ. Không publish network.
- [x] Chạy lại lệnh; export snapshot synthetic reviewed sang folder mới không checkout, chứng minh chỉ chứa file được phép và citation tự đủ. Xong khi reviewer và reader nhận artifact set khác nhau đúng quyền, activation local không âm thầm ghi đè chỉnh sửa.

### Task 6: Ask đọc KB thay vì cây source

**Tạo:** `plugins/kb/skills/ask/{SKILL.md,agents/openai.yaml}`; `tests/test_kb_ask.py`. Thêm CLI `inspect --index <local-index> --query <text> --output <new-result>`.

**Giao diện:** Trong `snapshots.py`, `retrieve_pages(index_path: Path, query: str, limit: int = 5) -> dict` trả page ref xếp hạng, claim descriptor được phép, coverage/freshness. Token matching xác định dùng capability/vocabulary/label claim; chọn page giới hạn, không dump cả corpus. Đi theo link local trong root KB export. Skill xử lý URL được phép chỉ định qua tool đọc host hiện có, không Python network fetch; access không hỗ trợ thì báo giới hạn, không fallback local.

- [x] Thêm test fail cho tìm page, label capability trùng, topic lạ, coverage stale/partial, claim conflict và link ngoài export. Test tĩnh skill assert URL ưu tiên và không yêu cầu nguồn ẩn; không chứng minh suy luận runtime đạt.
- [x] Chạy `python -B -m unittest discover -s tests -p test_kb_ask.py -v`; xác nhận red.
- [x] Làm retrieval local và hướng dẫn host: đọc index/page liên quan, trả điều kiện/ngoại lệ bắt buộc với citation portable, nêu version/conflict/gap, không suy trạng thái live từ rule tĩnh, báo gap không edit. URL-first không fallback sang dự án local khác. Input test cô lập chỉ snapshot và prompt, không raw evidence, builder packet hoặc answer key.
- [x] Chạy lại lệnh. Q1–Q6 ngữ nghĩa thật và xác minh không đọc source dành Task 9; chưa đánh dấu G4/G5 pass tại đây. Xong khi reader tìm được claim reviewed cần thiết mà không source tool.

### Task 7: Freshness, curator proposal giới hạn và áp dụng đã review

**Tạo:** `tools/knowledge_base/freshness.py`; `plugins/kb/skills/curate/{SKILL.md,agents/openai.yaml}`; `tests/test_kb_freshness.py`. Thêm CLI `check-changes`, `propose-update`, `apply-update`.

**Giao diện:** `detect_changes(previous: dict, current: dict, dependencies: dict) -> dict` trả ID đổi/xóa/đổi tên và ID claim/page ảnh hưởng; `make_proposal(snapshot: dict, changes: dict, replacement_draft: dict | None) -> dict`; `apply_proposal(proposal: dict, review: dict, current_catalog: dict, kb_root: Path, expected_index_digest: str) -> dict`. Proposal gồm digest snapshot/page/source gốc, digest draft đề xuất, claim đổi và `needs_review|unresolved|no_change`. Áp dụng tạo snapshot kế tiếp qua Task 5, không patch page bất biến tại chỗ.

- [x] Thêm test fail cho tài liệu đổi riêng code SHA giữ nguyên, đổi tên/xóa, dependency nguồn dùng chung, giữ page không liên quan, marker no-change no-model, context partial, source race, page/index reviewed sửa đồng thời và từ chối approval cũ.
- [x] Chạy `python -B -m unittest discover -s tests -p test_kb_freshness.py -v`; xác nhận red.
- [x] Làm so hash/ID, đăng ký rename giữ source ID rõ, dependency closure và status local. Bằng chứng đổi nhưng không được dùng không vô hiệu claim không liên quan; mất bằng chứng quyết định làm coverage bị ảnh hưởng needs re-verification. Cập nhật `docs/kb/status.json` atomic với digest overlay mong đợi và snapshot binding; không sửa page snapshot. Reader chỉ dùng status được cấp. Skill curator yêu cầu bằng chứng giới hạn khi có ảnh hưởng; no-change trả trước mọi hướng dẫn synthesis. Kiểm tra lại base/source/review digest ngay trước activation successor được duyệt; overlay cũ không khớp không được gắn snapshot mới.
- [x] Chạy lại lệnh; test chuỗi sửa code và tài liệu trong hai workspace synthetic sao chép riêng. Giữ source/map/snapshot gốc. Xong khi gap hoặc nguồn đổi cho correction review được, không tự publish.

### Task 8: Launcher tin cậy đã cài và packaging

**Tạo:** `plugins/kb/runtime/knowledge.py`; `plugins/kb/skills/{build-knowledge,ask,curate}/run.py`; `tests/test_kb_packaging.py`.
**Sửa:** `tools/stage_init_preview.py`, docs skill mới và README; chỉ sửa `plugins/kb/runtime/workflow.py` nếu thật sự cần bootstrap chung. Giữ nguyên ngữ nghĩa approval download init/setup.

**Giao diện:** `runtime.knowledge.main(plugin: Path, argv: list[str] | None = None) -> int` từ chối Python không isolated/no-site, chỉ tin `<installed-plugin>/preview/engine` và package path được phép hiện có, rồi gọi `tools.knowledge_base.__main__.main(argv)`. `run.py` mới theo bootstrap init hiện có với `python -I -S`; tham số CLI chung chọn operation, không executable do target cấp. Launcher engine làm được trên reader export không Git; setup map vẫn yêu cầu Git root.

- [x] Thêm test fail cho payload chưa assemble, target shadow `tools`/`runtime`, thiếu engine, loại source/evaluator và giữ init không ghi đè. Assert payload staged chỉ có module knowledge production cộng source-map/runtime asset hiện có; không package evaluator, key hoặc file sinh từ target.
- [x] Chạy `python -B -m unittest discover -s tests -p test_kb_packaging.py -v`; xác nhận red.
- [x] Stage `tools/knowledge_base` bên cạnh `tools/source_map` trong preview engine theo ignore hiện có. Thêm skill host explicit không tự invoke và OpenAI metadata theo convention hiện có; giữ payload Codex/Claude dùng chung. Không bump release metadata hoặc publish marketplace entry. Document command candidate, phân biệt generated/reviewed và remote acceptance còn pending.
- [ ] Chạy lại test mới cùng `python -B -m unittest discover -s tests -p test_plugin_init.py -v` và `... -p test_setup_workflow_acceptance.py -v`. Cấp `KB_TEST_INIT_PLUGIN` staged được phép cho đường subprocess đã cài; thiếu biến thì integration pending. Xong khi helper đóng gói chạy được; nghiệm thu signed-in host thật vẫn ở Task 9.

### Task 9: Nghiệm thu độc lập, rehearsal host và bàn giao giới hạn

**File:** Chỉ mở rộng test evaluator khi có lỗi harness mới. Tạo report song ngữ đã làm sạch `docs/reports/2026-12-22-evidence-based-kb-pilot.md` và `.vi.md` khi có bằng chứng thật; trước đó giữ cổng pending trong checkpoint plan. Hồ sơ hạn chế giữ target/key/output/trace thật.

**Giao diện:** Schedule/record/report Task 2; quyền Task 0; artifact production Task 3–8. Một tester độc lập vận hành holdout/chấm; controller review phạm vi, bằng chứng và verdict. Không reviewer mới từng slice hoặc chạy full suite lặp lại không lý do.

- [x] Trước candidate freeze, chạy `python -B -m unittest discover -s tests -v` một lần với cấu hình compiler/staged được phép. Ghi skip/fail chính xác, chỉ sửa regression có căn cứ. Ghi riêng việc debug primary ngoài nghiệm thu và chi phí; không gọi đáp án khám phá là 36 phiên cuối. Đóng băng implementation candidate, skill instruction, overlay và manifest model trước đo cuối.
- [ ] Tester validate manifest, tạo input worker không key. Cưỡng chế reader không checkout bằng giới hạn filesystem/tool host đã duyệt, không chỉ prompt. Host không giới hạn access được thì dừng đánh giá G5. Chạy rehearsal Codex đã cài thật: setup/init, bàn giao builder/review và ask trên capability synthetic; tách install/invocation host với subprocess CLI. Chi phí rehearsal ghi riêng, không giấu trong tuyên bố 36 phiên.
- [ ] Chạy 6 phiên builder, khóa kết quả draft đầu trước review, review C và export snapshot. Chạy 12 raw/12 KB theo thứ tự cặp xoay; tester giữ feedback holdout. Chạy hai lượt lặp đóng băng và bốn probe vòng đời primary. Dùng host-managed completion, giữ chi phí phiên fail/hết thời gian. Không retry loop hoặc thêm probe holdout.
- [ ] Chấm theo key đóng băng, chạy evaluator report, kiểm tra không lộ key/provenance. Báo G1–G8 riêng, builder C/B, reader KB/raw, duration/token/wake-up trước/sau và hòa vốn chuẩn bị/review/update. Metric thiếu hoặc môi trường blocked là pending, không pass. G3 rớt vì map hiện tại đủ thì báo chưa chứng minh cải thiện map. Không tuning kết quả holdout rớt rồi test lại cùng holdout.
- [ ] Controller đối chiếu diff cuối với spec được duyệt, output và ranh giới quyền; tester ghi nghiệm thu đã quan sát. Giữ payload/snapshot trước để rollback; rollback là dừng chọn candidate và kích hoạt snapshot local reviewed cũ với digest index mong đợi, không xóa thay đổi chủ sở hữu. Báo Codex/Claude/remote riêng. Không publish ra ngoài hoặc commit khi chưa có quyền rõ.

**Điều kiện xong:** Report cổng tái lập được hoặc verdict pending/fail rõ, có bước tiếp giới hạn. Không tuyên bố mọi ngôn ngữ/dự án hoặc tiết kiệm tổng thể từ mẫu nhỏ.

## Ánh xạ cổng–task và checkpoint bàn giao

| Cổng spec | Task sở hữu và bằng chứng |
| --- | --- |
| G1 | 0/2/3/9: source case độc lập, chấm graph chính xác và regression bảo vệ |
| G2 | 1/4/9: source reference hợp lệ và chấm độc lập draft đầu |
| G3 | 0/2/3/4/9: record builder A/B/C chung workflow, quality/token riêng scope |
| G4 | 5/6/9: snapshot reviewed cô lập, câu hỏi ngữ nghĩa/lượt lặp đóng băng |
| G5 | 1/5/6/9: quyền được phép, citation an toàn, chấm ngữ nghĩa và cưỡng chế cô lập |
| G6 | 2/9: sáu cặp KB/raw khớp mỗi scope và telemetry chi phí đầy đủ |
| G7 | 5/7/9: test race/no-change và bốn probe reader vòng đời quan sát thật |
| G8 | 8/9: helper đóng gói tin cậy cùng invocation host đã cài thật |

Checkpoint (2026-12-22): Task 1–8, phần bổ sung bố cục và intake cùng phần bổ sung ràng buộc bằng chứng đã triển khai local với dữ liệu synthetic; chưa commit gì. Ô chưa đánh dấu là việc còn mở. Đợt review độc lập không chạy test nào. Tác giả tái hiện cả mười hai phát hiện, thiếu sót partial clone và lỗi G3, G6 bằng test fail rồi sửa; chưa có ai độc lập kiểm tra lại các bản sửa. Full suite cuối chạy một lần: 415 test, 0 fail, 21 skip, dùng Roslyn runtime đã ghim. Các test skip cần compiler JavaScript/Vue hoặc biến trỏ tới plugin staged, nên bước nghiệm thu setup vẫn mở. Test qua launcher staged bao phủ intake, prepare, ask, kiểm tra không đổi và việc init từ chối ghi đè. Lượt rehearsal staged đầy đủ từ init tới update đã pass trước cả hai phần bổ sung và chưa chạy lại sau đó; không có model hay host đã đăng nhập tham gia. Phần bổ sung đọc không cần shell làm sau đó chỉ chạy test tập trung cho ask và packaging: 24 test, 0 fail. Full suite chưa chạy lại cho phần này. Phần bổ sung setup và key vòng đời sau đó chạy một nhóm test liên quan với helper mới: 236 test, 0 fail, 4 skip; full suite chưa chạy lại. Hai lượt thử staged với helper candidate local cũng pass. Helper tương thích chưa được publish. G1–G8 vẫn pending.

Đã chốt cho pilot này ngày 2026-12-22: chủ sở hữu bỏ trần token cố định; phiên vượt ngân sách có số đo được tính trong G6; partial clone ghi revision; manifest snapshot nêu phiên bản đầu vào; một capability cho mỗi KB root vẫn là giới hạn của pilot. Blocker: target và tài liệu được duyệt, đích xử lý, model và giới hạn thời gian, reader bị chặn nguồn thật sự và telemetry của worker. Tiếp theo: chủ sở hữu duyệt đầu vào Task 0, được chuẩn bị riêng theo run manifest schema 2, trước mọi phiên thật.

Tự review plan: đã đối chiếu coverage spec với bảng cổng, signature bên tạo/bên dùng, flag CLI, chuyển trạng thái review/freshness và identifier kỹ thuật hai ngôn ngữ. Đã kiểm tra link local và sự tương ứng task/checkbox. Đây chỉ là kiểm tra tài liệu; chưa chạy test implementation, target thật hoặc nghiệm thu runtime độc lập.
