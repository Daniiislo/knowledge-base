# Review adapter source map và đề xuất thống kê phân giải

[Bản tiếng Anh có thẩm quyền](2026-12-27-source-map-adapter-review.md).

Trạng thái: đã review; phạm vi triển khai đang đề xuất, chờ chủ dự án duyệt. Mốc: `feat/whole-repo-kb`, commit `6451f0bbf2ffc015265b32f833b57b34d52b7570`. Chưa đổi code sản phẩm hoặc graph hiện có.

## Ranh giới sản phẩm

Tuân theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.md), [bố trí adapter](../decisions/2026-12-18-source-map-layout.md), [ranh giới compiler](../decisions/2026-12-18-source-map-compiler.md), [nghiệm thu theo project](../decisions/2026-12-21-project-aware-source-map-acceptance.md) và [roadmap](../ROADMAP.md). Người dùng cần tìm đúng implementation và biết bằng chứng điều hướng còn thiếu ở đâu. Builder vẫn phải đọc code, test và tài liệu để xác lập knowledge nghiệp vụ. Thống kê tốt hơn tự nó chưa chứng minh phân giải tốt hơn hoặc KB trả lời tốt hơn.

Review bao phủ mọi định dạng và compiler profile đăng ký trong `tools/source_map/adapters/catalog.py`. Chưa có adapter Python hoặc Java; hai ngôn ngữ này vẫn là unsupported, không được áp kết luận về adapter đã triển khai.

## Phát hiện

1. **Cao: tổng unresolved đang trộn nhiều ý nghĩa.** `__main__._query`, `navigation.walk`, `view.create_view` và `build/evidence.prepare_evidence` dùng cờ nhị phân `resolution`. Lời gọi thư viện, thiếu context, thao tác động chưa hỗ trợ và thiếu declaration index đều có thể thành unresolved hoặc gap điều hướng. Các tổng này không đo độ chính xác hay recall lời gọi nội bộ.
2. **Cao: không thể khôi phục thông tin mà helper chưa ghi.** C# `ResolveTarget` gộp symbol metadata và implicit vào `external_or_implicit_target`. JS/TS compiler chỉ trả `compiler_diagnostic` hoặc `no_scoped_compiler_target` khi không nối được. Go `external_target` có thể là hàm thư viện chuẩn thật hoặc member chưa xác minh của package thay thế rỗng. Chỉ sửa thống kê không đủ tách chính xác.
3. **Trung bình: độ phủ reference khác độ phủ lời gọi.** Import, template, source script, link tài liệu và dependency CI nằm ở các mảng riêng trên node, không nằm trong `call_sites`. Không có unresolved call không có nghĩa các reference đã được phân giải. File skipped/unsupported và diagnostic cũng cần tổng riêng.
4. **Trung bình: mẫu số và chế độ phân tích khác nhau.** Go chủ động bỏ built-in và phép chuyển kiểu. JS/TS compiler bỏ biểu thức chưa nhận diện được tên lời gọi. Vue chủ yếu nối SFC/component. JS/TS thông thường có thể dùng quy tắc lexical hoặc compiler profile. Không thể xếp hạng các ngôn ngữ bằng một tỷ lệ chung từ những đầu ra này.

## Đề xuất theo adapter

Đây là đề xuất, chưa phải quyền triển khai mọi thay đổi compiler.

| Adapter / định dạng | Ranh giới quan sát được | Cải thiện đề xuất và kiểm chứng |
| --- | --- | --- |
| C# / Roslyn | Compilation theo project; gộp metadata và implicit; thiếu reference khiến context partial. | Tách đích metadata đã xác minh, member implicit, dynamic/delegate, thiếu declaration index và binding chưa rõ. Chỉ gắn nguyên nhân thiếu context khi diagnostic chứng minh. Chỉ sửa indexing sau khi fixture constructor/record tái hiện được lỗi. So trước/sau cùng bộ cross-project, overload, implicit, delegate và external. |
| JS/TS lexical | Binding có scope, chặn mutation, import tương đối; import khác trả `external_or_unconfigured_module`. | Giữ chế độ có giới hạn. Phân biệt alias cấu hình và package đã xác minh bằng metadata project literal được duyệt, không đoán theo tên. Test shadowing, reassignment, barrel và nhiều ứng viên. Báo backend riêng với compiler. |
| JS/TS/JSX/TSX compiler | Một virtual program với compiler options cố định; chưa đọc tsconfig/package của target; đích `.d.ts` có `declaration_only`. | Trước hết tách signature thư viện chuẩn, declaration-only được duyệt, dynamic/any, diagnostic và declaration chưa hỗ trợ index. Sau đó mới bổ sung input tsconfig/alias/reference theo từng project được duyệt, giới hạn in-memory host trong file được phép. Không biến declaration-only thành implementation. |
| Vue | Phân tích SFC/template có giới hạn và local registration Vue 2; compiler SFC không tạo đầy đủ call graph JS/TS của project. | Báo riêng script call, component reference và import. Chỉ thêm alias literal hoặc registration theo phiên bản khi có fixture đúng/sai. Component tính động và global registration vẫn chưa rõ nếu cấu hình được duyệt chưa chứng minh đích. |
| Go / go-types | Thư viện chuẩn và module nội bộ được phép; package khác thay bằng package rỗng; lời gọi interface trỏ tới interface; `implements` riêng. | Tách symbol ngoài đã xác minh với member thiếu dependency và thiếu scope nội bộ. Giữ ranh giới module/test/platform, hiện diagnostic thiếu context. Chỉ cân nhắc metadata dependency local được duyệt sau khi có bằng chứng mất đường gọi nội bộ; không tự tải package. Test interface, biến hàm, generic, module lồng và thiếu import. |
| Blazor | Nối component qua markup, namespace, import và metadata project tối thiểu được duyệt. | Tách thiếu project/namespace, component mơ hồ và markup động. Dùng lại project context được duyệt khi đủ; không suy diễn event handler chạy từ link component. Test component trùng tên ở app khác và namespace có điều kiện. |
| Razor `.cshtml` | View, layout/asset literal và model trong một app; C# facts xác minh model đủ điều kiện. | Tách thiếu context view/model với biểu thức động và thiếu file trong scope. Chỉ mở rộng `_ViewImports`/project literal bằng fixture; không khẳng định execution của Razor đã compile. |
| Web Forms | Code-behind chính xác, đăng ký control, kiểm tra hình dạng handler có giới hạn. | Tách thiếu code-behind, registration mơ hồ và chữ ký handler chưa hỗ trợ. Phân biệt kiểm tra hình dạng delegate với tương thích compiler đầy đủ. Test handler trùng tên và nhiều app. |
| Bash | Declaration hàm và link `source` literal có giới hạn; chưa có resolver lời gọi command/hàm tổng quát. | Báo độ phủ reference `source`, không phải độ phủ lời gọi hàm. Giữ rõ giả định anchoring; đường dẫn động, phụ thuộc CWD và substitution vẫn hiện rõ. Phân tích shell call tổng quát là phạm vi riêng. |
| PowerShell | Declaration hàm và dot-source literal neo vào script root. | Báo độ phủ dot-source; tách đường dẫn động, thiếu scope và invocation chưa hỗ trợ. Không import module hoặc chạy script để phân giải. |
| CSS | Import local literal, có bằng chứng điều kiện. | Tách URL ngoài, cú pháp động/chưa hỗ trợ và import local thiếu. Đây là độ phủ asset reference, không phải lời gọi. |
| Markdown | Link file/heading local literal với anchor được xác minh. | Tách URL ngoài, file thiếu trong scope và heading chưa xác minh. Tài liệu vẫn là đầu vào knowledge hạng nhất; phân giải link chưa chứng minh ngữ nghĩa tài liệu. |
| MSBuild / Web.config | Metadata/project reference literal; không đánh giá build graph; Web.config mang tính cấu trúc. | Tách reference có điều kiện/phụ thuộc property với file thiếu. Dùng lại context đã duyệt, không evaluate target. Không coi trích cấu trúc là xác minh execution. |
| package.json | Reference script chính xác trong package và đường dẫn Node entry có giới hạn. | Tách script chưa khai báo, file thiếu, ranh giới package và shell command chưa hỗ trợ. Mở rộng workspace cần metadata được duyệt và fixture riêng. |
| GitHub / GitLab CI | Workflow theo đường dẫn đăng ký chính xác, link job cùng workflow và đường dẫn script có giới hạn. | Tách action/include bên ngoài, expression, working directory chưa rõ và job/file local thiếu. Không fetch hoặc chạy action để phân giải. |

## Thay đổi thống kê đề xuất: batch triển khai đầu tiên

**Khuyến nghị:** sửa báo cáo trước, cải thiện bằng chứng từ helper ở các lát riêng có kiểm chứng. Phương án còn lại là viết lại compiler/context trên diện rộng, làm đổi nhiều contract và cần quyết định dependency trước khi đo hiệu quả.

- Giữ nguyên `resolution`, `reason` gốc, call edge và node identity của graph. Tính thêm `resolution_summary` có phiên bản từ facts đã có. Graph cũ vẫn đọc được, không cần tạo lại.
- Đặt bộ cộng thống kê ở helper trung lập ngôn ngữ. Classifier do adapter sở hữu diễn giải vocabulary reason của nó; catalog đăng ký classifier. Reason lạ hoặc thiếu vẫn là `unknown`, không bị bỏ qua hoặc đoán từ tên hàm.
- Chia call site đã phát ra thành `resolved_source`, `resolved_declaration_only` và `unresolved`. Chia unresolved thành `external_known`, `external_reference_unverified`, `external_or_implicit_legacy`, `outside_scope`, `dynamic`, `ambiguous`, `analysis_error`, `missing_context`, `adapter_limit` và `unknown`. `analysis_error` nghĩa là diagnostic chặn binding; nó chưa chứng minh source bị lỗi thay vì context phân tích chưa đầy đủ.
- **Quy tắc bằng chứng:** C# cũ `external_or_implicit_target` vẫn là nhóm gộp; Go cũ `external_target` chỉ xác lập reference ra ngoài, chưa xác minh symbol; JS/TS `no_scoped_compiler_target` và C# `no_compiler_target` vẫn unknown. Không suy ra thiếu dependency chỉ từ binding thất bại. Helper tương lai có thể cung cấp bằng chứng mạnh hơn.
- Gom theo ngôn ngữ, call kind và reason gốc. Chỉ ghi backend phân tích khi provenance chứng minh; nếu không báo `unknown`. Không đoán backend chỉ từ phần mở rộng file.
- Báo riêng từng họ reference: `module_references`, `vue_imports`, `vue_components`, `component_references`, `markup_references`, `source_references`, `dot_source_references`, `stylesheet_imports`, `document_links`, `project_references`, `script_references` và `ci_references`. Mỗi họ có total/resolved/unresolved/reason riêng. Không cộng các record này vào mẫu số call hoặc đếm edge thành call site bổ sung.
- Dùng cùng summary cho exact query, bounded walk và trang code map tiếng Anh/Việt. Query dùng toàn corpus; walk dùng caller/file đã thăm; view tuân thủ exclusion. Giữ detail và count unresolved cũ. Gap của builder vẫn giữ bằng chứng/reason gốc; batch này chưa đổi điều kiện claim đủ tiêu chuẩn.
- Không quan sát thấy call thì báo 0 và không có tỷ lệ. Graph cũ không có inventory call/reference thì availability là unknown. Luôn gọi tỷ lệ là **mức nối đích source trong các call site đã phát ra**, không phải accuracy, recall hoặc độ đầy đủ runtime.

## Contract, kiểm chứng và ranh giới bàn giao

Đầu vào: graph hiện có được phép đọc, tùy chọn chọn scope caller/file. Đầu ra: count và dữ liệu hiển thị xác định, có phiên bản schema và availability. Tính summary không cần đọc source, tải package hoặc chạy source.

Nghiệm thu batch đề xuất:

1. Mỗi call site đóng góp đúng một lần; tổng nhóm resolved và các nhóm unresolved bằng total quan sát được. Mỗi họ reference và từng ngôn ngữ tự đối soát.
2. Reason gộp của graph cũ vẫn hiện rõ gộp/unknown. Reason mới có fallback an toàn. Declaration-only không nhập với implementation.
3. Fixture gồm thư viện đã biết, member thiếu dependency chưa rõ, constructor implicit, interface/delegate/dynamic, overload, lỗi cú pháp, thiếu scope, thiếu inventory và nhiều call cùng dòng.
4. Không đổi target identity, tập edge, facts và thứ tự. Lần build mới chỉ được đổi provenance digest của tool identity như dự kiến; input không đổi ở cùng phiên bản mới vẫn lặp lại đúng byte. CLI và viewer cho cùng summary khi cùng scope; kiểm tra exclusion của UI và scope bounded walk.
5. Một tester độc lập kiểm tra batch, sau đó controller review. Chạy check adapter/CLI/navigation/view/packaging liên quan. Fixture pass không chứng minh installed host, phân giải project thật hoặc nghiệm thu KB.
6. Đổi resolver về sau cần case chọn từ source và đóng băng trước, báo correct/wrong/unresolved. Khẳng định hiệu năng hoặc tiết kiệm KB còn cần worker duration, worker tokens và controller wake-ups trước/sau; ở đây chưa khẳng định cải thiện đó.

Tham chiếu kiến trúc Graphify: quyết định compiler đã ghi v0.9.130, commit `8eb5e25e13da200fd8bef51aa07a45626f690acc`, tách extraction/assembly; spec Go ghi v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`, `graphify/extractors/go.py`, `graphify/go_dispatch.py` và `graphify/extractors/resolution.py`. Review này kiểm tra các quyết định trong repository, chưa đọc lại checkout upstream hoặc chạy parity. Trước khi sửa resolver, kiểm tra hành vi upstream liên quan; không sao chép code.

## Checkpoint

- Đã review HEAD branch được chỉ định, catalog, helper/resolver, các nơi thống kê và ranh giới được duyệt. Artifact eShop đã có cung cấp count chẩn đoán, không phải benchmark adapter mới.
- Một tester độc lập đã đối chiếu review với adapter đăng ký, contract helper/resolver, các consumer và tính tương đương Anh/Việt, không phát hiện vấn đề material. Đây chỉ là kiểm chứng tĩnh, sau đó controller review; chưa thay thế kiểm thử độc lập của phần triển khai đề xuất.
- Test có sẵn: lượt gom chạy 197 test, có 25 lỗi cấu hình Git và 65 skip. Chạy lại 16 module bị ảnh hưởng trong process riêng: 126 test, không failure/error, 61 skip. Lượt này cũng chạy được hai class từng lỗi setup ở lượt gom. Hai lượt có test trùng nhau, không cộng thành độ phủ mới. Compiler/runtime tùy chọn và staged plugin chưa được xác minh; static review không chứng minh installed host pass. Log chi tiết ở work record hạn chế truy cập.
- Chưa triển khai sản phẩm, cài dependency, scan target, commit, push hoặc publish.
- Quyết định tiếp: duyệt batch chỉ sửa thống kê ở trên. Sau đó lưu spec/plan song ngữ, triển khai, và giữ cải thiện theo ngôn ngữ thành đề xuất riêng.
