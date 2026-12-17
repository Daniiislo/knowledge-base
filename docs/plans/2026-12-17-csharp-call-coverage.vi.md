# Kế hoạch triển khai coverage call C#

Trạng thái: Đã hoàn thành triển khai và kiểm chứng cục bộ. [Spec](../specs/2026-12-17-csharp-call-coverage.md). [Bản tiếng Anh có thẩm quyền](2026-12-17-csharp-call-coverage.md).

1. Thêm fixture compiler-clean và test thất bại cho bốn phần, gồm shadow/overload/ownership. Lưu baseline source ngoài checkout để review diff file untracked.
2. Mở rộng extractor C#: local declaration/lexical scope; signature/argument/captured binding theo callable; conditional receiver. Thêm field `CallSite` theo cách additive, giữ assembly trung lập.
3. Thay gate zero-argument/name-only bằng overload policy riêng C#. Áp dụng ưu tiên local function/binding, bare/this trong type sở hữu và receiver typing; giữ unresolved reason. Giữ awaited-result path và semantics thận trọng.
4. Cập nhật test cũ khi các kỳ vọng loại trừ đã được thay thế có chủ đích. Assert ownership/site mới và negative an toàn cũ; không nới lỏng ambiguity.
5. Chạy full suite và một tester/reviewer adversarial độc lập cho batch. Tái hiện/sửa finding quan trọng qua test. Chạy lại Graphify 0.9.130 và Roslyn trên cùng input cũ/mới; báo coverage và đúng target theo site riêng với logical pair.

Tham chiếu: Graphify commit `27692ddcecec0e183315329e8f418a7c1ff62244`, release đã cài 0.9.130. Đọc conditional parser và lexical binding trong `extractors/engine.py`, signature resolution C# trong `extract.py`, và `resolver_registry.py`. Tự triển khai; giữ common traversal ngoài extractor. Ghi matched/deliberate/unverified tại checkpoint cuối.

## Checkpoint

- Quyền: đủ bốn phần, test độc lập và runtime comparison; không thêm dependency/publish.
- Quyết định: làm tại checkout hiện tại, phần lớn file đang untracked; giữ thay đổi chủ sở hữu, không thêm worktree hay commit.
- Interface: extractor sở hữu signature/scope/argument; resolver C# ánh xạ index sang ID; assembly chung serialize marker trung lập và kết quả language pass.
- Baseline: 49 test pass ở batch trước; comparison thấy thiếu coverage và ba target sai của upstream. Batch này tăng coverage có bằng chứng, không đưa lại các target sai.
- Quyết định theo phản hồi chủ sở hữu: giữ một file extractor C# và file resolver C# hiện có. Gộp các helper file tạm; parsing/schema/dispatch chung vẫn nằm ngoài adapter ngôn ngữ.
- Đã triển khai: bare/this/static call theo lexical scope, positional overload với type evidence, local function/capture có tên, conditional site/edge và unresolved reason. Definition column/signature metadata phân biệt overload cùng dòng.
- Evidence TDD: feature test thất bại trước rồi pass. Tester độc lập bắt lỗi kiểu literal unsigned lớn; regression và Roslyn xác nhận sửa đúng. Controller bổ sung regression pattern/for/deconstruction/out-var shadowing, foreach scope leakage, CLR-looking type tương đối và ranh giới capture trong lambda chưa hỗ trợ. Đã rút thay đổi capture-readiness sau khi Roslyn chứng minh fixture vi phạm CS0841.
- Suite cuối: 62 test pass, gồm 13 test method mới và subcase. Không đổi production sau lần chạy này.
- Độc lập: 27 kiểm tra exact-site pass trên source đã gộp. Ba probe compiler-clean cuối xác nhận relative `System.Int32`, identity-vs-generic overload và ownership trong lambda chưa hỗ trợ. Không còn blocker trong batch đã review.
- Runtime đối chiếu: 44 case tổng hợp cùng input chạy qua Graphify 0.9.130 và mapper; 39 case compiler-clean. Cả 76 cạnh mapper phát ra trong tập sạch đều khớp Roslyn theo source position, signature và target declaration column. `SourceMapTour` đạt 7/7 logical relationship có tên, fixture callable mới 14/14. Loại case invalid; các control lặp được đếm riêng từng case.
- Bám Graphify: cấu hình ngôn ngữ, AST facts, resolution pass theo scope. Khác có chủ đích: physical declaration ID, overload theo evidence thay vì thứ tự khai báo, unresolved reason, assembly trung lập và Git/data boundary cục bộ. Advanced signature, lambda owner vô danh, inherited/chained dispatch tổng quát và host/release chưa được xác minh. Không tuyên bố đầy đủ C# hay cải thiện hiệu năng.
- Whitespace check working tree pass. Snapshot chủ sở hữu đã stage còn cảnh báo dòng trắng EOF; file working tree đã sửa mà không thay index. Giữ nguyên staged changes; batch này không stage, commit hay publish.
- Tiếp theo: chủ sở hữu review thay đổi hoàn chỉnh và coverage matrix trước khi mở rộng surface tiếp theo.

## Phần bổ sung cho điều hướng

Hiển thị cảnh báo phân tích một phần trong graph và kết quả query. Nối chuỗi
field/property public của instance từ biến cục bộ hoặc tham số có kiểu khai
báo khi mỗi bước xác định được đúng một kiểu. Chưa hỗ trợ lookup qua lớp cha,
indexer hoặc chuỗi bắt đầu từ giá trị trả về của hàm. Xem
[hợp đồng CLI](../SOURCE_MAP_CLI.md).

Đã đối chiếu Graphify commit `27692ddcecec0e183315329e8f418a7c1ff62244`
(`tests/test_csharp_member_chain_calls.py`, `tests/test_partial_extraction_warning.py`)
và chạy Graphify 0.9.130 ở chế độ code-only. Trên một fixture xuyên file
biên dịch hợp lệ, cả hai nối đúng lời gọi trực tiếp và receiver một bước;
KB nối thêm được chuỗi hai bước. Đây là kết quả của fixture, không phải
tuyên bố parity tổng quát. Với fixture C# lỗi cú pháp, lượt chạy Graphify CLI
không báo riêng file đó. KB lưu cảnh báo có vị trí và không gán lời gọi trong
hàm ẩn danh cho method bao ngoài.

## Tiêu chí chất lượng điều hướng C#

Giữ vị trí lời gọi đã thấy mà không tự chọn cấu hình build. Nếu một hàm có
biên dịch có điều kiện, để các lời gọi chưa xác định, kể cả lời gọi sau
directive có thể bị ảnh hưởng bởi biến cục bộ. Khi directive nằm ở cấp
khai báo, áp dụng chính sách thận trọng với suy luận từ hoặc đến file bị
ảnh hưởng. Báo vùng property/accessor có logic mà chưa có caller trong graph.

Đã chạy lại cùng 18 lời gọi biên dịch hợp lệ với Roslyn và Graphify 0.9.130
(chỉ code). Roslyn xác nhận nhánh #if hoạt động khác nhau khi bật và tắt
define tổng hợp. Graphify sinh cạnh từ cả hai nhánh; KB giữ hai vị trí ở
trạng thái chưa xác định và không sinh cạnh. Graphify đọc được các ca getter
và property dạng biểu thức đã thử; KB báo rõ vùng chưa phân tích, không
gán sai caller. Cả 7 cạnh lời gọi KB sinh ra đều khớp Roslyn trong bộ ca
chủ đích khó này (7/18 được nối, không phải độ phủ trên repo thực tế).
Hai blocker review đã xử lý cho bản điều hướng v1; không đặt mục tiêu
phân giải tương đương compiler.

## Review độc lập và refactor giữ nguyên kết quả

Giữ riêng extractor C# (đọc cú pháp và dữ kiện của file) và resolver (nối
tham chiếu xuyên file). Parser, registry và bước dựng graph dùng chung
vẫn nằm bên ngoài hai phần này. Đổi tên helper và chỉ mục nội bộ để rõ
vai trò. Receiver đơn và receiver dạng chuỗi dùng chung một bộ lọc ứng
viên instance method. Không đổi lệnh CLI, trường JSON, quy tắc phân giải,
kỳ vọng của test hay phần đã stage.

68 test pass cả trước và sau. JSON chuẩn hóa trùng từng byte trên graph
fixture đa ngôn ngữ, 62 graph regression và 30 biến thể query. Dùng
Graphify 0.9.130 code-only và Roslyn để đối chiếu, không suy rộng cho
mọi cú pháp C#.

Việc sửa riêng từ review độc lập: lời gọi thường `w.Go()` trên `W?`,
với `W` là struct và có extension method phù hợp cho `W?`, có thể bị
nối nhầm tới instance method của `W`. Resolver hiện bỏ `?` trước khi
tìm instance method. Refactor không đổi kết quả; lượt sửa riêng sau đó có
regression cho tham số, biến cục bộ, field, property và record struct.
Lời gọi thường trên nullable value type được giữ unresolved với lý do
`nullable_value_receiver`. Lời gọi có điều kiện vẫn nối được instance
method bên trong khi đủ bằng chứng. Lời gọi trên struct thường và nullable
reference vẫn giữ hành vi cũ. Lượt này không bổ sung phân giải extension method.
